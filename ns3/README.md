# Checking the simulator against ns-3

The main results come from the Python simulator. This folder flies the same short flights in
ns-3 with 5G-LENA, a public 5G simulator written by others, to see whether both rank the
schedulers the same way.

| File | Purpose |
|---|---|
| `uav-endurance/endurance-scheduler.*` | Our scheduler and the battery deadline, built on the PF scheduler of 5G-LENA |
| `uav-endurance/uav-cell.cc` | One flight |
| `compare.py` | Writes the flights, runs them in Python and compares the results |
| `run_flights.sh` | Runs every flight with every scheduler in ns-3 |

## Result

![Downloads finished in Python and ns-3 at light and heavy load](../docs/figures/ns3.png)

Twenty random flights of 30 s with 10 users. When the cell is overloaded (load 1.5) both simulators
give the same order: ours, max rate, PF, round robin. At light load (0.3) all four are level.

Ours minus each baseline at load 1.5, in percentage points of downloads finished with 95%
confidence intervals over the same flights:

| | vs PF | vs round robin | vs max rate |
|---|---|---|---|
| Python | +22.5 ± 6.4 | +29.0 ± 5.5 | +14.0 ± 5.3 |
| ns-3 | +24.0 ± 6.3 | +27.0 ± 6.1 | +9.0 ± 4.0 |

**The lead over max rate depends on what counts as finished.** ns-3 counts a file at 99% of its
bytes (see below). If every byte must arrive, the lead over max rate at load 1.5 is 2 ± 5 points,
which is level, and at light load ours is about 7 points behind both max rate and round robin.
PF, which our rule uses to share the cell, falls by about as much, so the lead over PF hardly
changes (+22.5 ± 5.7).

The 99% rule was chosen after trial flights showed files stuck above 99.8%, before the runs above.

The check covers short flights with small files. SRPT and the other sweeps were run in Python only.
Full tables: `docs/figures/ns3.csv` and `docs/figures/ns3_paired.csv`.

## What is shared and what is not

Both simulators get the same user distances, line of sight, shadowing, file sizes, arrival times
and flight time. ns-3 uses its own path loss code, fast fading, channel reports, link adaptation,
retransmissions and protocol stack. RR, PF and MR in ns-3 are the ones that ship with 5G-LENA.

Settings that matter:

- **Channel reports (CSI-RS) for everyone, every 10 ms.** By default 5G-LENA measures a user only
  while it is served, which hides every user who waits.
- **Phone power of 23 dBm plus the 5 dBi drone antenna.** The default of 2 dBm loses every
  acknowledgement from weak users, and their downloads stop.
- **RLC UM instead of AM.** In 5G-LENA v5.4, AM reports sent but unconfirmed data as waiting. When a
  file ends that can stay with the scheduler, which then keeps giving the finished user empty slots.
- **A file is finished at 99%.** A few packets fail every retransmission. A real app would ask for
  them again; the model has no app, so the last percent is ignored for every scheduler.
- **No beamforming**, so users can share a slot in frequency, as in the Python model.

## Steps

ns-3 needs Linux; WSL works. These versions belong together: ns-3.49 and 5G-LENA v5.4.

```bash
sudo apt install g++ cmake ninja-build ccache libeigen3-dev libsqlite3-dev
git clone --depth 1 --branch ns-3.49 https://gitlab.com/nsnam/ns-3-dev.git ~/fyp/ns-3
git clone --depth 1 --branch 5g-lena-v5.4.y https://gitlab.com/cttc-lena/nr.git ~/fyp/ns-3/contrib/nr
cp -r ns3/uav-endurance ~/fyp/ns-3/scratch/
cd ~/fyp/ns-3
./ns3 configure -d optimized -G Ninja --enable-modules=nr,flow-monitor,config-store,applications,internet-apps
ninja -C cmake-cache -j 6 scratch_uav-endurance_uav-cell
```

Then, from the root of this repository:

```bash
uv run python ns3/compare.py export
bash ns3/run_flights.sh results/ns3 6
uv run python ns3/compare.py report
```

The 160 runs took 70 minutes with 6 at a time on a 16-thread laptop. The script skips finished runs,
so it can be stopped and started again. Use fewer at a time if memory runs short. `report` prints
the tables and writes the figure to `docs/figures/`.

Set `NS3_DIR` if ns-3 is not in `~/fyp/ns-3`.
