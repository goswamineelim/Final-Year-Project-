"""Finite downloads: one file per user, with random size and arrival time."""

import math

import numpy as np
from numpy.typing import NDArray

from .config import TrafficConfig


def draw_traffic(
    cfg: TrafficConfig,
    rng: np.random.Generator,
    n_slots: int,
    slot_s: float,
    capacity_bits: float,
) -> tuple[NDArray[np.int64], NDArray[np.float64]]:
    """Arrival slots and file sizes, by default with total ``load * capacity_bits`` on average."""
    window = cfg.arrival_window * n_slots
    if cfg.arrival_window_s is not None:
        window = cfg.arrival_window_s / slot_s
    if window > n_slots:
        raise ValueError("users would arrive after the drone has left")
    arrivals = np.sort(rng.uniform(0, window, cfg.users)).astype(np.int64)
    arrivals = np.minimum(arrivals, n_slots - 1)
    mean_bits = cfg.load * capacity_bits / cfg.users
    if cfg.mean_size_mb is not None:
        mean_bits = cfg.mean_size_mb * 8e6
    sigma2 = math.log(1 + cfg.size_cv**2)
    factor = rng.lognormal(-sigma2 / 2, math.sqrt(sigma2), cfg.users)
    sizes = np.maximum(np.round(mean_bits * factor), 1.0)
    return arrivals, sizes
