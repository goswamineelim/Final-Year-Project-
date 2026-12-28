"""Run many paired flights in parallel and store them with everything needed to repeat them."""

import json
import os
import subprocess
from collections.abc import Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from . import __version__
from .bound import offline_bound
from .config import SimConfig
from .engine import simulate
from .metrics import mean_ci, summarize
from .scenario import build_scenario

# Method label -> (scheduler, scheduler settings it fixes)
METHODS: dict[str, tuple[str, dict[str, Any]]] = {
    "rr": ("rr", {}),
    "pf": ("pf", {}),
    "mr": ("mr", {}),
    "srpt": ("srpt", {}),
    "srpt-ca": ("srpt-ca", {}),
    "endurance-count": ("endurance", {"objective": "count"}),
    "endurance-bits": ("endurance", {"objective": "bits"}),
    # Ablations, in the tables but not in the figures.
    "endurance-pf": ("endurance", {"protected_order": "pf", "leftover_order": "pf"}),
    "endurance-blind": ("endurance", {"battery_estimate_error": 1000.0}),  # never runs out
}


@dataclass(frozen=True)
class Sweep:
    parameter: str
    values: list[Any]
    label: str
    base: dict[str, Any] = field(default_factory=dict)
    seeds: int | None = None

    def apply(self, cfg: SimConfig) -> SimConfig:
        for key, value in self.base.items():
            cfg = cfg.with_value(key, value)
        return cfg


def _flight(task: tuple[SimConfig, int, Any]) -> list[dict[str, Any]]:
    cfg, seed, value = task
    sc = build_scenario(cfg, seed)
    common = {
        "seed": seed,
        "value": value,
        "users": cfg.traffic.users,
        "bound_completed": offline_bound(sc, "count"),
        "bound_useful_bits": offline_bound(sc, "bits"),
    }
    rows = []
    for method, (name, fixed) in METHODS.items():
        c = cfg
        for key, val in fixed.items():
            c = c.with_value(f"scheduler.{key}", val)
        variant = replace(sc, cfg=c)
        rows.append({"method": method, **common, **summarize(variant, simulate(variant, name))})
    return rows


def default_workers() -> int:
    """Leave half the machine free; each worker also holds a channel trace in memory."""
    return max(1, min(8, (os.cpu_count() or 2) // 2))


def run_grid(
    cfg: SimConfig,
    seeds: Iterable[int],
    parameter: str | None = None,
    values: Sequence[Any] = (0,),
    workers: int | None = None,
) -> pd.DataFrame:
    """Every method on every (value, seed) flight. Methods share the flight, so pairs match."""
    configs = [(cfg.with_value(parameter, v) if parameter else cfg, v) for v in values]
    tasks = [(c, s, v) for c, v in configs for s in seeds]
    workers = workers or default_workers()
    if workers == 1:
        results = [_flight(t) for t in tasks]
    else:
        with ProcessPoolExecutor(workers) as pool:
            results = list(pool.map(_flight, tasks))
    return pd.DataFrame([row for rows in results for row in rows])


def paired_difference(df: pd.DataFrame, metric: str, a: str, b: str) -> pd.DataFrame:
    """Mean of ``a - b`` over matching flights, with a 95% confidence half-width."""
    wide = df.pivot(index=["value", "seed"], columns="method", values=metric)
    diff = wide[a] - wide[b]
    rows = []
    for value, group in diff.groupby(level="value"):
        mean, half = mean_ci(group.to_numpy())
        rows.append({"value": value, "mean": mean, "ci95": half, "n": len(group)})
    return pd.DataFrame(rows)


def load_sweep(path: str | Path) -> dict[str, Sweep]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return {name: Sweep(**spec) for name, spec in data.items()}


def current_commit() -> str:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], capture_output=True, text=True, check=True
        ).stdout.strip()

    try:
        return git("rev-parse", "HEAD") + ("-dirty" if git("status", "--porcelain") else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def save_run(
    folder: Path, df: pd.DataFrame, cfg: SimConfig, commit: str, extra: dict[str, Any]
) -> None:
    """Store results. Read ``commit`` before the runs start, so it names the code that ran."""
    folder.mkdir(parents=True, exist_ok=True)
    df.to_csv(folder / "runs.csv", index=False)
    meta = {"config": cfg.model_dump(), "commit": commit, "version": __version__, **extra}
    (folder / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
