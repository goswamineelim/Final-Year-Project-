"""Finite downloads: one file per user, with random size and arrival time."""

import math

import numpy as np
from numpy.typing import NDArray

from .config import TrafficConfig


def draw_traffic(
    cfg: TrafficConfig, rng: np.random.Generator, n_slots: int, capacity_bits: float
) -> tuple[NDArray[np.int64], NDArray[np.float64]]:
    """Arrival slots and file sizes whose expected total is ``load * capacity_bits``."""
    arrivals = np.sort(rng.uniform(0, cfg.arrival_window * n_slots, cfg.users)).astype(np.int64)
    sigma2 = math.log(1 + cfg.size_cv**2)
    factor = rng.lognormal(-sigma2 / 2, math.sqrt(sigma2), cfg.users)
    sizes = np.maximum(np.round(cfg.load * capacity_bits / cfg.users * factor), 1.0)
    return arrivals, sizes
