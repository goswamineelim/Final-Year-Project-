# Design note

## The rule

Every 100 ms, and whenever a user arrives, the scheduler:

1. estimates the time each download still needs: `queue / smoothed whole-cell rate`;
2. reads the flight time left from the battery and subtracts a 5% safety margin;
3. walks through the users in priority order and protects each download that still fits;
4. serves protected users by proportional fair (PF) and gives leftover resources to the others.

The priority is shortest time first (`count`) or most file bits per second of airtime (`bits`).
While every download fits, everyone is protected and the rule is exactly PF.

An earlier formula boosted every user who could finish *with the whole cell to themselves*.
With ten equal downloads and time for six, it boosts all ten equally, acts like PF and finishes
none. A test covers this example.

## Model

- **Radio:** 3.5 GHz, 30 kHz spacing, 0.5 ms slots, 106 resource blocks (40 MHz) in 14 groups,
  TDD pattern DDDSU, one spatial layer.
- **Rates:** SINR to CQI to MCS with 3GPP TS 38.214 Table 1 values and the SINR-gap model
  that 5G-LENA uses for CQI. CQI arrives 10 ms late. Outer-loop adaptation aims at 10% losses.
- **Channel:** 3GPP TR 38.901 RMa path loss (base-station height 10 to 150 m), shadowing, and
  Rician or Rayleigh fading correlated in time and frequency.
- **Energy:** rotary-wing hover power from Zeng, Xu and Zhang (arXiv:1804.02238, Table I:
  100 N drone). It gives 1,370 W, plus 50 W for the radio. 10% of the battery is kept for
  the return.
- **Traffic:** one download per user, log-normal sizes, arrivals in the first 80% of the flight.

All schedulers replay the same flights, so comparisons are paired by seed.

## Reading the results

- **Useful data per joule** is finished data divided by the energy of the whole flight. That
  energy is the same for every scheduler, so the metric ranks schedulers exactly as finished
  data does. No scheduler here saves energy.
- **Load** compares offered traffic with the cell rate under equal sharing. Weak users need far
  more airtime, so the cell is overloaded well below 1.0. `airtime_load` in the raw results
  gives the airtime needed relative to the flight.
- **Offline bound** is an upper limit from linear-programming duality. It can be loose, so
  distance from it is not proof of a poor scheduler.
- **CQI delay 0** still has about 10% losses, because outer-loop adaptation aims for them.

## Findings

Differences are ours (`endurance-count`) minus the baseline in percentage points of downloads
finished, with 95% confidence intervals over the same flights. Each sweep's full table is
`docs/figures/<sweep>_paired.csv`.

| Load | vs PF | vs max rate | vs SRPT | vs channel-aware SRPT |
|---|---|---|---|---|
| 0.25 | -0.4 ± 0.4 | 0.0 ± 0.0 | +0.1 ± 0.2 | 0.0 ± 0.0 |
| 0.5 | 0.0 ± 0.6 | +1.1 ± 0.8 | +1.9 ± 0.8 | +1.0 ± 0.7 |
| 0.75 | +3.8 ± 1.8 | +3.0 ± 1.1 | +3.1 ± 0.9 | +1.9 ± 1.0 |
| 1.0 | +9.7 ± 2.0 | +3.8 ± 1.4 | +3.2 ± 1.0 | +2.1 ± 0.8 |
| 1.5 | +20.8 ± 2.5 | +7.3 ± 2.2 | +2.3 ± 0.9 | +0.8 ± 1.0 |

- **The gain over PF grows as time gets short.** With the same files, it is 24 points on a
  300 Wh battery and nothing on 700 Wh or more. A heavier drone has the same effect as a
  smaller battery.
- **It costs the slowest users.** At load 1.0 the 5th-percentile throughput is 1.6 Mbit/s,
  against 2.7 with PF and 1.1 with channel-aware SRPT.
- **It costs speed.** Mean user throughput is 23 Mbit/s against 58 to 61 with SRPT, because
  sharing keeps downloads open for longer. Jain's index is also slightly lower than SRPT's.
- **It does not beat max rate on useful data per joule** at load 1.0 or above. This holds for
  both of our variants. The gain there is over PF, by 28% at load 1.0.
- **The battery estimate matters.** With a 5% error either way ours stays ahead of
  channel-aware SRPT. At 10% it is level or barely ahead. At 25% too low it loses by 4 points,
  though it still beats PF.
- **The order inside the protected set matters.** With SRPT order inside, ours loses 1.3 ± 0.8
  points to channel-aware SRPT. The lead over SRPT comes from combining protection with
  channel-aware sharing, not from protection alone.
- **Protecting only near the end is worse.** Active in the last 300 s only, ours is level with
  channel-aware SRPT. In the last 60 s it is 3 points behind.
- **Very old channel reports** (100 ms) remove the lead over SRPT but not the lead over PF.

- **ns-3 gives the same order on short flights.** With 10 users, 30 s flights and load 1.5, ours
  leads PF by 24.0 ± 6.3 points in ns-3 and 22.5 ± 6.4 in Python. It leads max rate by 9.0 ± 4.0
  and 14.0 ± 5.3. If ns-3 must deliver every byte instead of 99%, the lead over max rate is gone
  (2 ± 5) and the lead over PF stays. Details are in `ns3/README.md`.

Many comparisons are shown, so a single interval that just misses zero is weak evidence.

## Limits

- One drone at a fixed point, downlink only, ideal backhaul, no interference, no wind.
- The scheduler knows each file's remaining size and, except in the battery-error sweep, the
  exact usable energy.
- Lost data returns to the queue at once: no HARQ round trip or soft combining.
- No TCP and no full protocol stack. The ns-3 check covers short flights and RR, PF, max rate and
  ours. SRPT and the other sweeps were run only here.
- RMa was not made for drones, and its line-of-sight probability ignores height. The altitude
  sweep uses the Al-Hourani suburban line-of-sight model instead.
- Max-rate ties go to the user who arrived first.
