# Design note

## The rule

Every 100 ms, and whenever a user arrives, the scheduler:

1. estimates the time each download still needs: `queue / smoothed whole-cell rate`;
2. reads the flight time left from the battery and subtracts a 5% safety margin;
3. walks through the users in priority order and protects each download that still fits;
4. gives each resource-block group to the protected user with the highest
   `(rate now / usual rate) / (time still needed)^0.25`, and what they leave to the others by
   channel-aware SRPT, `rate now / queue`.

The priority is shortest time first (`count`) or most file bits per second of airtime (`bits`).

The first factor of the score serves users when their channel is good by their own standards, as
proportional fair (PF) does. The second prefers downloads close to the end. An exponent
(`finish_bias`) of 0 ignores the time left and 1 is channel-aware SRPT. If the battery estimate says
no time is left, nobody is protected and everyone is served by channel-aware SRPT.

Combining file size and channel quality is not new: see Aalto and others on
[size-based opportunistic scheduling](https://aaltodoc.aalto.fi/items/77571767-9954-477d-bb2c-7606bff339d4).
What this project adds is the battery deadline.

**Earlier versions.** The first version shared by PF both inside and outside the protected set. It is
kept as `endurance-pf`. The exponent 0.25 was chosen on seeds 1000 to 1011 and confirmed on seeds 3000
to 3023, which are not in the reported results.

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
| 0.5 | -0.4 ± 0.6 | +0.7 ± 0.7 | +1.4 ± 0.6 | +0.6 ± 0.7 |
| 0.75 | +3.3 ± 1.9 | +2.6 ± 1.2 | +2.7 ± 0.9 | +1.4 ± 1.0 |
| 1.0 | +9.4 ± 2.2 | +3.6 ± 1.5 | +3.0 ± 0.9 | +1.9 ± 0.7 |
| 1.5 | +21.7 ± 2.6 | +8.2 ± 2.3 | +3.2 ± 0.8 | +1.7 ± 0.8 |

- **The gain over PF grows as time gets short.** With the same files, it is 25 points on a
  300 Wh battery and nothing on 700 Wh or more. A heavier drone has the same effect as a
  smaller battery.
- **The battery deadline matters.** `endurance-blind` is the same rule told that the battery never
  runs out. Ours finishes 3.1 ± 1.1 points more at load 1.0 and 6.7 ± 1.3 more at 1.5. When time is
  not short, knowing the deadline changes nothing.
- **It is much faster than the first version and finishes about as many.** Against `endurance-pf`
  the mean user gets 48 instead of 23 Mbit/s at load 1.0. Finished downloads differ by -0.2 ± 0.6
  points at load 1.0 and +0.9 ± 0.7 at 1.5.
- **It costs the slowest users.** At load 1.0 the 5th-percentile throughput is 1.8 Mbit/s,
  against 2.7 with PF and 1.1 with channel-aware SRPT. At load 1.5 it is 0.2 against 1.8 with PF,
  and also below the 0.7 of the first version.
- **SRPT is still faster on average:** 58 to 61 Mbit/s against 48 at load 1.0.
- **It does not beat max rate on useful data per joule** at load 1.0 or above. This holds for
  both of our variants. The gain there is over PF, by 25% at load 1.0.
- **A poor battery estimate does little harm.** Ours stays ahead of channel-aware SRPT and PF with
  errors up to 25% either way. The first version lost to SRPT when the estimate was 25% too low.
- **The order inside the protected set matters.** With plain SRPT order inside, ours loses 1.2 ± 0.8
  points to channel-aware SRPT. PF order finishes as many as the mixed order but is much slower.
- **`finish_bias` trades finished downloads for speed.** At load 1.0 raising it from 0 to 1 moves the
  mean user from 22 to 58 Mbit/s and the lead over channel-aware SRPT from 2.8 ± 0.9 points to none.
  On these flights 0.1 finishes 0.8 ± 0.7 points more than the 0.25 we use, at 36 instead of 48 Mbit/s.
  The setting was fixed beforehand on other seeds, so it was not changed to fit this result.
- **Knowing the deadline early helps.** With protection active only in the last 300 s, ours is level with
  channel-aware SRPT. In the last 600 s it leads by 1.5 ± 0.8 points, and all flight by 1.8 ± 0.8.
- **Old channel reports** (100 ms) leave a lead of 1.5 ± 0.8 points over channel-aware SRPT and
  raise the lead over PF to 22 points.
- **ns-3 agrees on short flights, except that SRPT is level.** With 10 users, 30 s flights and load
  1.5, ours leads PF by 27.0 ± 6.5 points in ns-3 and 22.5 ± 6.4 in Python, and max rate by
  11.5 ± 4.4 and 14.0 ± 5.3. Against channel-aware SRPT it is 0.5 ± 1.8 in ns-3 and 2.0 ± 1.9 in
  Python. Details are in `ns3/README.md`.

Many comparisons are shown, so a single interval that just misses zero is weak evidence.

## Limits

- One drone at a fixed point, downlink only, ideal backhaul, no interference, no wind.
- The scheduler knows each file's remaining size and, except in the battery-error sweep, the
  exact usable energy.
- Lost data returns to the queue at once: no HARQ round trip or soft combining.
- No TCP and no full protocol stack. The ns-3 check covers short flights at two loads. The other
  sweeps were run only here.
- RMa was not made for drones, and its line-of-sight probability ignores height. The altitude
  sweep uses the Al-Hourani suburban line-of-sight model instead.
- Max-rate ties go to the user who arrived first.
