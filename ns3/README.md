# Checking the simulator against ns-3

The main results come from the Python simulator. This folder flies the same short flights in
ns-3 with 5G-LENA, a public 5G simulator written by others, to see whether both rank the
schedulers the same way.

| File | Purpose |
|---|---|
| `uav-endurance/endurance-scheduler.*` | Our scheduler and the battery deadline, built on 5G-LENA. Without a battery it is channel-aware SRPT |
| `uav-endurance/uav-cell.cc` | One flight |
| `compare.py` | Writes the flights, runs them in Python and compares the results |
| `run_flights.sh` | Runs every flight with every scheduler in ns-3 |

## Result

![Downloads finished in Python and ns-3 at light and heavy load](../docs/figures/ns3.png)

Twenty random flights of 30 s with 10 users. When the cell is overloaded (load 1.5) both simulators
put ours and channel-aware SRPT first, then max rate, PF and round robin. At light load (0.3) all five
are level.

Ours minus each baseline at load 1.5, in percentage points of downloads finished with 95%
confidence intervals over the same flights:

| | vs PF | vs round robin | vs max rate | vs channel-aware SRPT |
|---|---|---|---|---|
| Python | +22.5 ± 6.4 | +29.0 ± 5.5 | +14.0 ± 5.3 | +2.0 ± 1.9 |
| ns-3 | +27.0 ± 6.5 | +30.5 ± 6.3 | +11.5 ± 4.4 | +0.5 ± 1.8 |

**ns-3 does not show a lead over SRPT.** The two finish the same number in 17 of 20 flights. The lead
in the main results is about 2 points, too small to see with 20 short flights of 10 users.

Mean user speed at load 1.5 in ns-3 is 55 Mbit/s with ours, 59 with SRPT, 47 with max rate and 20 with
PF. Python gives 51, 57, 42 and 22.

The check covers short flights with small files. The other sweeps were run in Python only.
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
- **Lost packets are sent again.** A few packets fail every radio retransmission. A packet counts as
  lost once a later one has been in for 100 ms, and after 1 s of silence one extra packet is sent. A
  file is finished only when every byte has arrived. The phone's request for the packet is not
  simulated. Under 0.1% of packets are sent again.
- **One rate for the whole band.** 5G-LENA's default is a single channel report per user, so ours and
  SRPT choose users by that. The Python model has a report for each resource-block group.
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
bash ns3/run_flights.sh results/ns3 5
uv run python ns3/compare.py report
```

The 200 runs take about two hours with 5 at a time on a 16-thread laptop. The script skips finished
runs, so it can be stopped and started again. Use fewer at a time if memory runs short. `report` prints
the tables and writes the figure to `docs/figures/`.

Set `NS3_DIR` if ns-3 is not in `~/fyp/ns-3`.
