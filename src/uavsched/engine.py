"""Compiled slot loop. It applies the rules in ``schedulers/`` and is tested against them."""

import math

import numpy as np
from numba import njit
from numpy.typing import NDArray

from .phy import Q_MAX, Q_MIN, Q_OFFSET, Q_STEP_DB
from .reference import OLLA_MAX_DB, OLLA_MIN_DB, Result
from .scenario import Scenario

SCHEDULERS = ("rr", "pf", "mr", "srpt", "srpt-ca", "endurance")
_RR, _PF, _MR, _SRPT, _SRPT_CA, _ENDURANCE = range(6)
_ORDERS = ("mixed", "pf", "srpt")
_ORDER_MIXED, _, _ORDER_SRPT = range(3)

F = NDArray[np.float64]
I = NDArray[np.int64]  # noqa: E741
B = NDArray[np.bool_]


@njit(cache=True)
def _admit(
    active: I, n_active: int, need: F, total: F, budget: float, by_bits: bool, admitted: B
) -> None:
    admitted[:] = False
    considered = np.zeros(n_active, dtype=np.bool_)
    for _ in range(n_active):
        pick, top = -1, -np.inf
        for k in range(n_active):
            i = active[k]
            if considered[k] or not np.isfinite(need[i]):
                continue
            score = total[i] / need[i] if by_bits else -need[i]
            if score > top:
                pick, top = k, score
        if pick < 0:
            return
        considered[pick] = True
        i = active[pick]
        if need[i] <= budget:
            admitted[i] = True
            budget -= need[i]


@njit(cache=True)
def _run(
    kind: int,
    sinr_q: NDArray[np.int8],
    arrival: I,
    size: F,
    prbs: I,
    slot_share: F,
    bits_per_prb: F,
    threshold: I,
    n_slots: int,
    usable_j: float,
    power_w: float,
    slot_s: float,
    block_slots: int,
    delay: int,
    step_up: float,
    step_down: float,
    w: float,
    smoothing: float,
    endgame_s: float,
    period: int,
    margin: float,
    by_bits: bool,
    order: int,
    bias: float,
    leftover_srpt: bool,
) -> tuple[I, F, int, int, int]:
    n, groups = sinr_q.shape[1], sinr_q.shape[2]
    queue = size.copy()
    unassigned = np.zeros(n)
    delivered, average, cell_rate, olla = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n)
    got, need = np.zeros(n), np.zeros(n)
    acked, sent_by = np.zeros(n), np.zeros(n)
    rates = np.zeros((n, groups))
    level = np.zeros((n, groups), dtype=np.int64)
    done = np.full(n, -1, dtype=np.int64)
    seen, admitted = np.zeros(n, dtype=np.bool_), np.zeros(n, dtype=np.bool_)
    owner = np.empty(groups, dtype=np.int64)
    active = np.empty(n, dtype=np.int64)
    n_active = 0
    mean_share = slot_share.mean()
    used = sent = nacks = 0
    last_rr = last_admission = -1
    arrived = False
    next_event = 0  # rebuild the active list only when it can change

    for slot in range(n_slots):
        block = slot // block_slots
        if slot >= next_event:
            n_active, next_event = 0, n_slots
            for i in range(n):
                if arrival[i] > slot:
                    next_event = min(next_event, arrival[i])
                elif done[i] < 0:
                    active[n_active] = i
                    n_active += 1
        if n_active == 0:
            continue
        for k in range(n_active):
            i = active[k]
            if seen[i] and slot % block_slots:
                continue
            shift = math.floor(olla[i] / Q_STEP_DB)
            total = 0.0
            for g in range(groups):
                q = sinr_q[max(block - delay, 0), i, g] + shift
                level[i, g] = int(min(max(q, Q_MIN), Q_MAX)) + Q_OFFSET
                rates[i, g] = bits_per_prb[level[i, g]] * prbs[g]
                total += rates[i, g]
            a = smoothing if seen[i] else 1.0
            cell_rate[i] = (1 - a) * cell_rate[i] + a * (total * mean_share / slot_s)
            if not seen[i]:
                seen[i] = arrived = True
        share = slot_share[slot % len(slot_share)]
        if share == 0:
            continue

        for k in range(n_active):
            i = active[k]
            unassigned[i] = queue[i]
            got[i] = acked[i] = sent_by[i] = 0.0
            if kind >= _SRPT:
                need[i] = queue[i] / cell_rate[i] if cell_rate[i] > 0 else np.inf
        if kind == _ENDURANCE and endgame_s > 0:
            remaining_s = (usable_j - slot * power_w * slot_s) / power_w
            if remaining_s <= endgame_s and (
                arrived or last_admission < 0 or slot - last_admission >= period
            ):
                last_admission = slot
                arrived = False
                _admit(active, n_active, need, size, remaining_s * (1 - margin), by_bits, admitted)

        for turn in range(groups):
            g = (turn + slot) % groups  # rotate, or round robin pins a user to the short group
            pick, top, pick_first = -1, -np.inf, False
            for k in range(n_active):
                i = active[k]
                r = rates[i, g]
                if unassigned[i] <= 0 or r <= 0:
                    continue
                first = False
                if kind == _RR:
                    score = -float(i) if i > last_rr else -float(i + n)
                elif kind == _MR:
                    score = r
                elif kind == _SRPT:
                    score = -need[i]
                elif kind == _SRPT_CA:
                    score = r / queue[i]
                else:
                    first = kind == _ENDURANCE and admitted[i]
                    if first and order == _ORDER_MIXED:
                        score = r / max(cell_rate[i], 1e-9) / need[i] ** bias
                    elif first and order == _ORDER_SRPT:
                        score = -need[i]
                    elif kind == _ENDURANCE and not first and leftover_srpt:
                        score = r / queue[i]
                    else:
                        score = r / max(average[i], 1e-9)
                if pick < 0 or (first and not pick_first) or (first == pick_first and score > top):
                    pick, top, pick_first = i, score, first
            owner[g] = pick
            if pick >= 0:
                last_rr = pick
                unassigned[pick] -= rates[pick, g] * share

        for g in range(groups):
            i = owner[g]
            if i < 0:
                continue
            used += prbs[g]
            sent += 1
            sent_by[i] += 1
            if sinr_q[block, i, g] + Q_OFFSET >= threshold[level[i, g]]:
                bits = min(rates[i, g] * share, queue[i])
                queue[i] -= bits
                got[i] += bits
                acked[i] += 1
            else:
                nacks += 1
        for k in range(n_active):
            i = active[k]
            if sent_by[i] > 0:
                ok = acked[i] / sent_by[i]
                olla[i] += step_up * ok - step_down * (1 - ok)
                olla[i] = min(max(olla[i], OLLA_MIN_DB), OLLA_MAX_DB)
            delivered[i] += got[i]
            average[i] = (1 - w) * average[i] + w * got[i]
            if queue[i] <= 0:
                done[i] = slot
                delivered[i] = size[i]
                next_event = slot + 1
    return done, delivered, used, sent, nacks


def simulate(sc: Scenario, name: str) -> Result:
    """Replay a scenario with one scheduler."""
    if name not in SCHEDULERS:
        raise ValueError(f"unknown scheduler {name!r}; choose from {', '.join(SCHEDULERS)}")
    c = sc.cfg
    down = c.radio.olla_step_db
    out = _run(
        SCHEDULERS.index(name),
        sc.sinr_q,
        sc.arrival_slot,
        sc.size_bits,
        sc.rbg_prbs,
        sc.slot_share,
        sc.link.bits_per_prb,
        sc.link.threshold,
        sc.n_slots,
        sc.usable_energy_j * (1 + c.scheduler.battery_estimate_error),
        sc.power_w,
        c.radio.slot_s,
        c.channel.block_slots,
        c.channel.cqi_delay_blocks,
        down * c.radio.target_bler / (1 - c.radio.target_bler),
        down,
        1 / c.scheduler.pf_window_slots,
        c.scheduler.rate_smoothing,
        math.inf if c.scheduler.endgame_s is None else c.scheduler.endgame_s,
        c.scheduler.admission_period_slots,
        c.scheduler.safety_margin,
        c.scheduler.objective == "bits",
        _ORDERS.index(c.scheduler.protected_order),
        c.scheduler.finish_bias,
        c.scheduler.leftover_order == "srpt-ca",
    )
    return Result(*out)
