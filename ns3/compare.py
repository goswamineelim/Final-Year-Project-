"""Fly the same short flights in Python and ns-3 and compare how the schedulers rank.

uv run python ns3/compare.py export    write the flights and the Python results
bash ns3/run_flights.sh                run ns-3 on them (inside Linux or WSL)
uv run python ns3/compare.py report    compare the two
"""

import argparse
from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from uavsched.config import SimConfig
from uavsched.engine import simulate
from uavsched.metrics import jain_index, mean_ci
from uavsched.plots import STYLE
from uavsched.scenario import Scenario, build_scenario

METHODS = {"RR": "rr", "MR": "mr", "PF": "pf", "Endurance": "endurance"}
LOOK = {"Endurance": "endurance-count", "MR": "mr", "PF": "pf", "RR": "rr"}


def config(load: float, users: int, duration: float) -> SimConfig:
    return (
        SimConfig()
        .model_copy(update={"service_time_s": duration})
        .with_value("traffic.users", users)
        .with_value("traffic.load", load)
    )


def metrics(
    size_bits: np.ndarray,
    arrival_s: np.ndarray,
    finish_s: np.ndarray,
    got_bits: np.ndarray,
    t: float,
) -> dict[str, float]:
    """The same measures for both simulators. An unfinished file has a negative finish time."""
    done = finish_s >= 0
    speed = got_bits / (np.where(done, finish_s, t) - arrival_s)
    return {
        "finished": float(done.sum()),
        # ns-3 counts a file as finished at 99%. This counts only files with every byte.
        "every_byte": float((got_bits >= size_bits - 0.5).sum()),
        "useful_mbit": float(size_bits[done].sum()) / 1e6,
        "delivered_mbit": float(got_bits.sum()) / 1e6,
        "p5_mbps": float(np.percentile(speed, 5)) / 1e6,
        "jain": jain_index(speed),
    }


def python_metrics(sc: Scenario, scheduler: str) -> dict[str, float]:
    result = simulate(sc, scheduler)
    slot = sc.cfg.radio.slot_s
    done = result.completion_slot >= 0
    finish = np.where(done, (result.completion_slot + 1) * slot, -1.0)
    return metrics(
        sc.size_bits, sc.arrival_slot * slot, finish, result.delivered_bits, sc.n_slots * slot
    )


def export(a: argparse.Namespace) -> None:
    a.out.mkdir(parents=True, exist_ok=True)
    rows = []
    for load in a.loads:
        cfg = config(load, a.users, a.duration)
        for seed in range(a.seeds):
            sc = build_scenario(cfg, seed)
            assert sc.users is not None
            # ns-3 sends whole bytes, so give Python the same whole-byte files.
            size_bytes = np.ceil(sc.size_bits / 8).astype(np.int64)
            sc = replace(sc, size_bits=size_bytes * 8.0)
            flight = pd.DataFrame(
                {
                    "distance_m": sc.users.distance_m,
                    "los": sc.users.los.astype(int),
                    "shadow_db": sc.users.shadow_db,
                    "arrival_s": sc.arrival_slot * cfg.radio.slot_s,
                    "size_bytes": size_bytes,
                }
            )
            flight.to_csv(a.out / f"flight_{load}_{seed}.csv", index_label="user")
            for label, name in METHODS.items():
                rows.append(
                    {"load": load, "seed": seed, "method": label, **python_metrics(sc, name)}
                )
    pd.DataFrame(rows).to_csv(a.out / "python.csv", index=False)
    (a.out / "duration").write_text(f"{a.duration}\n", encoding="utf-8")
    print(f"{len(a.loads) * a.seeds} flights in {a.out}")


def read_ns3(folder: Path) -> pd.DataFrame:
    duration = float((folder / "duration").read_text(encoding="utf-8"))
    rows = []
    for path in sorted(folder.glob("ns3_*.csv")):
        _, method, load, seed = path.stem.split("_")
        u = pd.read_csv(path)
        values = metrics(
            u.size_bytes.to_numpy() * 8.0,
            u.arrival_s.to_numpy(),
            u.finish_s.to_numpy(),
            u.received_bytes.to_numpy() * 8.0,
            duration,
        )
        rows.append({"load": float(load), "seed": int(seed), "method": method, **values})
    return pd.DataFrame(rows)


def report(a: argparse.Namespace) -> None:
    both = pd.concat(
        [
            pd.read_csv(a.out / "python.csv").assign(simulator="Python"),
            read_ns3(a.out).assign(simulator="ns-3"),
        ]
    )
    keys = ["simulator", "load", "method"]
    means = both.groupby(keys).mean().drop(columns="seed")
    paired = pd.concat([paired_gain(both, m) for m in ("finished", "every_byte")])
    print(means.round(2).to_string())
    print(paired.round(2).to_string(index=False))
    both.to_csv(a.out / "both.csv", index=False)
    a.figures.mkdir(parents=True, exist_ok=True)
    means.round(3).to_csv(a.figures / "ns3.csv", lineterminator="\n")
    paired.round(3).to_csv(a.figures / "ns3_paired.csv", index=False, lineterminator="\n")
    plot(both, a.figures / "ns3.png")


def paired_gain(both: pd.DataFrame, metric: str) -> pd.DataFrame:
    """Our files minus each baseline's on the same flights, with 95% confidence intervals."""
    rows = []
    for (simulator, load), group in both.groupby(["simulator", "load"]):
        wide = group.pivot(index="seed", columns="method", values=metric)
        for other in ("PF", "RR", "MR"):
            diff = (wide["Endurance"] - wide[other]).to_numpy()
            if np.isnan(diff).any():
                raise SystemExit(f"{simulator} at load {load} is missing flights")
            mean, half = mean_ci(diff)
            rows.append((metric, simulator, load, other, mean, half, len(diff)))
    columns = ["metric", "simulator", "load", "ours_minus", "files", "ci95", "flights"]
    return pd.DataFrame(rows, columns=columns)


def plot(both: pd.DataFrame, out: Path) -> None:
    """Files finished in each simulator, one panel per load."""
    loads = sorted(both["load"].unique())
    fig, axes = plt.subplots(1, len(loads), figsize=(10, 4), sharey=True, squeeze=False)
    for ax, load in zip(axes[0], loads, strict=True):
        for i, (method, style) in enumerate(LOOK.items()):
            name, colour, _ = STYLE[style]
            for j, simulator in enumerate(("Python", "ns-3")):
                chosen = (both["method"] == method) & (both["simulator"] == simulator)
                files = both.loc[chosen & (both["load"] == load), "finished"].to_numpy()
                mean, half = mean_ci(files)
                x = j + (i - 1.5) * 0.2
                ax.bar(x, mean, 0.18, color=colour, label=name if j == 0 else None)
                ax.errorbar(x, mean, yerr=half, color="black", linewidth=1, capsize=2)
                ax.text(x, mean + half + 0.15, f"{mean:.1f}", ha="center", fontsize=9)
        ax.set_xticks([0, 1], ["Python", "ns-3"])
        ax.set_title(f"Load {load}", fontsize=10)
        ax.set_ylim(0, 11)
        ax.grid(axis="y", alpha=0.25)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0][0].set_ylabel("Downloads finished of 10")
    handles, labels = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=4, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    fig.savefig(out, dpi=160)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("command", choices=["export", "report"])
    p.add_argument("--out", type=Path, default=Path("results/ns3"))
    p.add_argument("--figures", type=Path, default=Path("docs/figures"))
    p.add_argument("--loads", type=float, nargs="+", default=[0.3, 1.5])
    p.add_argument("--seeds", type=int, default=20)
    p.add_argument("--users", type=int, default=10)
    p.add_argument("--duration", type=float, default=30.0)
    a = p.parse_args()
    {"export": export, "report": report}[a.command](a)


if __name__ == "__main__":
    main()
