"""Command line: ``uavsched run``, ``uavsched sweep`` and ``uavsched plot``."""

import argparse
import json
import time
from pathlib import Path

import pandas as pd

from .config import SimConfig, load_config
from .experiments import load_sweep, run_grid, save_run
from .plots import METRICS, plot_sweep


def _table(df: pd.DataFrame) -> str:
    cols = ["completed_share", "useful_bits_per_joule", "p5_throughput_bps", "jain", "nack_rate"]
    return df.groupby(["value", "method"])[cols].mean().round(3).to_string()


def _config(path: str | None) -> SimConfig:
    return load_config(path) if path else SimConfig()


def _run(a: argparse.Namespace) -> None:
    cfg = _config(a.config)
    seeds = range(a.first_seed, a.first_seed + a.seeds)
    df = run_grid(cfg, seeds, workers=a.workers)
    save_run(Path(a.out) / a.name, df, cfg, {"seeds": list(seeds)})
    print(_table(df))


def _sweep(a: argparse.Namespace) -> None:
    cfg = _config(a.config)
    specs = load_sweep(a.sweeps)
    unknown = set(a.only or []) - specs.keys()
    if unknown:
        raise SystemExit(f"unknown sweep: {', '.join(sorted(unknown))}")
    for name in a.only or specs:
        spec = specs[name]
        seeds = range(a.first_seed, a.first_seed + (a.seeds or spec.seeds or 20))
        base = spec.apply(cfg)
        start = time.time()
        df = run_grid(base, seeds, spec.parameter, spec.values, a.workers)
        extra = {"seeds": list(seeds), "parameter": spec.parameter, "label": spec.label}
        save_run(Path(a.out) / name, df, base, extra)
        print(f"{name}: {len(df)} runs in {time.time() - start:.0f} s", flush=True)


def _plot(a: argparse.Namespace) -> None:
    for runs in sorted(Path(a.out).glob("*/runs.csv")):
        meta = json.loads((runs.parent / "meta.json").read_text(encoding="utf-8"))
        if "parameter" not in meta:
            continue
        df = pd.read_csv(runs)
        target = Path(a.figures) / f"{runs.parent.name}.png"
        plot_sweep(df, meta["label"], target)
        summary = df.groupby(["value", "method"])[list(METRICS)].agg(["mean", "std"])
        summary.columns = ["_".join(c) for c in summary.columns]
        summary.round(6).to_csv(target.with_suffix(".csv"))
        print(target)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="uavsched", description=__doc__)
    sub = parser.add_subparsers(required=True)
    for name, func in (("run", _run), ("sweep", _sweep)):
        p = sub.add_parser(name)
        p.set_defaults(func=func)
        p.add_argument("--config", help="YAML file; defaults apply to anything it omits")
        p.add_argument("--first-seed", type=int, default=0)
        p.add_argument("--workers", type=int)
        p.add_argument("--out", default="results")
        if name == "run":
            p.add_argument("--name", default="run")
            p.add_argument("--seeds", type=int, default=20)
        else:
            p.add_argument("--sweeps", default="configs/sweeps.yaml")
            p.add_argument("--seeds", type=int, help="overrides the sweep file")
            p.add_argument("--only", nargs="+", help="names from the sweep file")
    p = sub.add_parser("plot")
    p.set_defaults(func=_plot)
    p.add_argument("--out", default="results")
    p.add_argument("--figures", default="docs/figures")
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
