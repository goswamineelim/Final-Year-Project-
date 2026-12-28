# Endurance-aware 5G NR scheduling for a battery-powered UAV base station

A drone carrying a 5G base station can hover only until its battery runs low. Standard
schedulers ignore that deadline, so many downloads are cut off when the drone leaves. This
project simulates the downlink slot by slot and compares standard schedulers with one that
serves the downloads it can still finish before landing.

## Results

![Downloads finished, useful data, slowest users and fairness against load](docs/figures/load.png)

Thirty users and 30 random flights per point. At load 1.0 the requests need about 2.3 times the
airtime available, and at 1.5 about 3.4 times.

| Scheduler | Finished of 30, load 1.0 | Finished of 30, load 1.5 | Slowest 5%, load 1.0 (Mbit/s) | Mean user, load 1.0 (Mbit/s) |
|---|---|---|---|---|
| Ours (`endurance-count`) | **25.9** | **23.2** | 1.8 | 48 |
| Channel-aware SRPT | 25.4 | 22.7 | 1.1 | 58 |
| SRPT | 25.0 | 22.2 | 0.3 | **61** |
| Max rate | 24.9 | 20.7 | 1.1 | 50 |
| Proportional fair | 23.1 | 16.7 | **2.7** | 18 |
| Round robin | 20.4 | 14.5 | 1.2 | 16 |

- **Against PF** ours finishes 9.4 ± 2.2 percentage points more downloads at load 1.0 and
  21.7 ± 2.6 at 1.5, and the mean user is over 2.5 times as fast. When everything fits (load 0.5
  and below) it finishes no more.
- **Against channel-aware SRPT** the lead is small: 1.9 ± 0.7 points at load 1.0 and 1.7 ± 0.8 at
  1.5.
- **The battery deadline is what helps.** The same rule without it finishes 3.1 ± 1.1 points fewer
  at load 1.0 and 6.7 ± 1.3 fewer at 1.5.
- **Costs:** under overload PF serves the slowest users better, by a factor of ten at load 1.5 (1.8
  against 0.2 Mbit/s). SRPT gives a higher mean speed.
- **Useful data per joule** beats PF by 25% at load 1.0 but only equals max rate.
- **Battery estimate:** the lead over PF and SRPT holds with errors up to 25% either way.
- **Checked against ns-3:** on short overloaded flights ns-3 with 5G-LENA also puts ours clearly
  ahead of max rate, PF and round robin. Ours and SRPT are level there. See
  [ns3/README.md](ns3/README.md).

Ranges are 95% confidence intervals on differences over the same flights. More in
[docs/design.md](docs/design.md#findings).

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
| `srpt-ca` | Channel-aware SRPT: best current rate for the data left, per resource-block group |
| `endurance-count` | Ours: protect the set of downloads that finishes the most users |
| `endurance-bits` | Ours: protect the set that finishes the most data |

`src/uavsched/schedulers/` holds readable versions. `engine.py` holds the compiled versions,
which tests check against the readable ones.

The model, its assumptions and its limits are in [docs/design.md](docs/design.md).
