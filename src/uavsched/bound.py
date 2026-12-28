"""Offline upper bound: what perfect knowledge of the future could achieve at best.

Allow fractional downloads and give each user a price ``mu`` per delivered bit. For any
prices, weak LP duality gives

    best <= sum over resources of max_i(mu_i * rate_i) + sum_i max(0, value_i - mu_i * size_i)

so the smallest value over a price grid is still a valid upper bound. Rates use the true
SINR, which no real scheduler sees.
"""

from typing import Literal

import numpy as np
from numba import njit
from numpy.typing import NDArray

from .phy import Q_OFFSET
from .scenario import Scenario

F = NDArray[np.float64]


@njit(cache=True)
def _resource_value(
    sinr_q: NDArray[np.int8],
    arrival_block: NDArray[np.int64],
    bits_per_prb: F,
    prbs: NDArray[np.int64],
    block_weight: F,
    prices: F,
) -> F:
    blocks, users, groups = sinr_q.shape
    grid = prices.shape[0]
    total, top = np.zeros(grid), np.zeros(grid)
    for b in range(blocks):
        for g in range(groups):
            top[:] = 0.0
            for i in range(users):
                if arrival_block[i] > b:
                    continue
                r = bits_per_prb[sinr_q[b, i, g] + Q_OFFSET]
                if r > 0:
                    for k in range(grid):
                        top[k] = max(top[k], prices[k, i] * r)
            total += top * (prbs[g] * block_weight[b])
    return total


def offline_bound(sc: Scenario, objective: Literal["count", "bits"], grid: int = 24) -> float:
    """Upper bound on finished downloads (``count``) or on their total size (``bits``)."""
    value = np.ones(len(sc.size_bits)) if objective == "count" else sc.size_bits
    bits = sc.link.bits_per_prb
    step = max(1, len(sc.sinr_q) // 2000)
    sample = bits[sc.sinr_q[::step].astype(np.int64) + Q_OFFSET]
    mean_rate = np.maximum((sample * sc.rbg_prbs).sum(axis=2).mean(axis=0), 1e-9)
    density = value * mean_rate / sc.size_bits
    # Price of one slot of the cell: from free up to the most valuable user.
    price = np.concatenate([[0.0], np.geomspace(density.min() / 2, density.max(), grid - 1)])
    mu = np.minimum(value / sc.size_bits, price[:, None] / mean_rate)
    shares = sc.slot_share[np.arange(sc.n_slots) % len(sc.slot_share)]
    weight = np.add.reduceat(shares, np.arange(0, sc.n_slots, sc.cfg.channel.block_slots))
    arrival_block = sc.arrival_slot // sc.cfg.channel.block_slots
    used = _resource_value(sc.sinr_q, arrival_block, bits, sc.rbg_prbs, weight, mu)
    left = np.maximum(value - mu * sc.size_bits, 0).sum(axis=1)
    return float((used + left).min())
