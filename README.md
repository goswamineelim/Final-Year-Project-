# Endurance-aware 5G NR scheduling for a battery-powered UAV base station

A drone carrying a 5G base station can hover only until its battery runs low. Standard
schedulers ignore that deadline, so many downloads are cut off when the drone leaves. This
project simulates the downlink slot by slot and compares standard schedulers with one that
serves the downloads it can still finish before landing.

## Quick start

Install [uv](https://docs.astral.sh/uv/), then:

```
uv sync
uv run pytest -n 4
uv run uavsched run --seeds 5
```

A 20-minute flight takes about one second per scheduler on a laptop running on mains power.

## Rebuild every figure

```
uv run uavsched sweep
uv run uavsched plot
```

`sweep` runs everything in `configs/sweeps.yaml` and stores raw results, settings, seeds and
the git commit under `results/`. Use `--only load users` to run some of them. `plot` writes
figures and summary tables to `docs/figures/`. Keep the laptop plugged in, and don't edit the
source while a sweep runs, because each worker process loads it again.

## Schedulers

| Name | Rule |
|---|---|
| `rr` | Round robin |
| `pf` | Proportional fair |
| `mr` | Best current rate |
| `srpt` | Shortest remaining time first |
| `srpt-ca` | Shortest remaining time first, decided per resource-block group |
| `endurance-count` | Ours: protect the set of downloads that finishes the most users |
| `endurance-bits` | Ours: protect the set that finishes the most data |

`src/uavsched/schedulers/` holds readable versions. `engine.py` holds the compiled versions,
which tests check against the readable ones.

The model, its assumptions and its limits are in [docs/design.md](docs/design.md).
