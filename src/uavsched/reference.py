"""Plain-Python slot loop. Slow, but easy to read; tests hold the compiled engine to it."""

from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from .phy import Q_MAX, Q_MIN, Q_OFFSET, Q_STEP_DB
from .scenario import Scenario
from .schedulers import SlotView, make_scheduler

OLLA_MIN_DB, OLLA_MAX_DB = -6.0, 3.0


@dataclass
class Result:
    completion_slot: NDArray[np.int64]  # -1 when the download never finished
    delivered_bits: NDArray[np.float64]
    prbs_used: int
    blocks_sent: int
    nacks: int
    log: list[tuple[int, NDArray[np.int64]]] | None = field(default=None, repr=False)


def simulate_reference(sc: Scenario, name: str, log: bool = False) -> Result:
    cfg = sc.cfg
    sched = make_scheduler(name, cfg.scheduler)
    n, groups = len(sc.size_bits), len(sc.rbg_prbs)
    block_slots, delay = cfg.channel.block_slots, cfg.channel.cqi_delay_blocks
    slot_s = cfg.radio.slot_s
    mean_share = sc.slot_share.mean()
    step_down = cfg.radio.olla_step_db
    step_up = step_down * cfg.radio.target_bler / (1 - cfg.radio.target_bler)
    believed_j = sc.usable_energy_j * (1 + cfg.scheduler.battery_estimate_error)
    w = 1 / cfg.scheduler.pf_window_slots

    queue = sc.size_bits.copy()
    delivered, average, cell_rate, olla = (np.zeros(n) for _ in range(4))
    rates = np.zeros((n, groups))
    used_level = np.zeros((n, groups), dtype=np.int64)
    done = np.full(n, -1, dtype=np.int64)
    seen = np.zeros(n, dtype=bool)
    history: list[tuple[int, NDArray[np.int64]]] = []
    prbs = sent = nacks = 0

    for slot in range(sc.n_slots):
        block = slot // block_slots
        active = [i for i in range(n) if sc.arrival_slot[i] <= slot and done[i] < 0]
        for i in active:
            if seen[i] and slot % block_slots:
                continue
            report = sc.sinr_q[max(block - delay, 0), i].astype(np.int64)
            level = np.clip(report + int(np.floor(olla[i] / Q_STEP_DB)), Q_MIN, Q_MAX) + Q_OFFSET
            used_level[i] = level
            rates[i] = sc.link.bits_per_prb[level] * sc.rbg_prbs
            now = rates[i].sum() * mean_share / slot_s
            a = cfg.scheduler.rate_smoothing if seen[i] else 1.0
            cell_rate[i] = (1 - a) * cell_rate[i] + a * now
            seen[i] = True
        share = sc.slot_share[slot % len(sc.slot_share)]
        if share == 0 or not active:
            continue

        used_j = slot * sc.power_w * slot_s
        remaining_s = (believed_j - used_j) / sc.power_w
        view = SlotView(slot, rates, cell_rate, queue, delivered, average, active, remaining_s)
        sched.begin_slot(view)
        owner = np.full(groups, -1, dtype=np.int64)
        unassigned = queue.copy()
        for k in range(groups):
            g = (k + slot) % groups  # rotate, or round robin pins a user to the short group
            candidates = [i for i in active if unassigned[i] > 0 and rates[i, g] > 0]
            if candidates:
                owner[g] = sched.pick(view, g, candidates)
                unassigned[owner[g]] -= rates[owner[g], g] * share

        got = np.zeros(n)
        acked = np.zeros(n)
        sent_by = np.zeros(n)
        for g in range(groups):
            i = owner[g]
            if i < 0:
                continue
            prbs += int(sc.rbg_prbs[g])
            sent += 1
            sent_by[i] += 1
            if sc.sinr_q[block, i, g] + Q_OFFSET >= sc.link.threshold[used_level[i, g]]:
                bits = min(rates[i, g] * share, queue[i])
                queue[i] -= bits
                got[i] += bits
                acked[i] += 1
            else:
                nacks += 1
        for i in active:
            if sent_by[i]:
                ok = acked[i] / sent_by[i]
                olla[i] += step_up * ok - step_down * (1 - ok)
                olla[i] = min(max(olla[i], OLLA_MIN_DB), OLLA_MAX_DB)
            delivered[i] += got[i]
            average[i] = (1 - w) * average[i] + w * got[i]
            if queue[i] <= 0:
                done[i] = slot
                delivered[i] = sc.size_bits[i]
        if log:
            history.append((slot, owner))
    return Result(done, delivered, prbs, sent, nacks, history if log else None)
