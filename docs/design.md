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

## Limits

- One drone at a fixed point, downlink only, ideal backhaul, no interference, no wind.
- The scheduler knows each file's remaining size and, except in the battery-error sweep, the
  exact usable energy.
- Lost data returns to the queue at once: no HARQ round trip or soft combining.
- No TCP and no full protocol stack. Results have not been checked against ns-3.
- RMa was not made for drones, and its line-of-sight probability ignores height. The altitude
  sweep uses the Al-Hourani suburban line-of-sight model instead.
- Max-rate ties go to the user who arrived first.
