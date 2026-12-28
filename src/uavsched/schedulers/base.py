"""What a scheduler may see: only values a real gNB (plus the drone's battery) can supply."""

from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ..config import SchedulerConfig


@dataclass
class SlotView:
    slot: int
    rates: NDArray[np.float64]  # bits per slot for (user, group), from reported CQI
    cell_rate_bps: NDArray[np.float64]  # smoothed rate if the user had the whole cell
    queue_bits: NDArray[np.float64]
    delivered_bits: NDArray[np.float64]
    average_bits: NDArray[np.float64]  # exponential average of bits per slot
    active: list[int]
    remaining_s: float

    def time_needed(self, user: int) -> float:
        rate = self.cell_rate_bps[user]
        return float(self.queue_bits[user] / rate) if rate > 0 else float("inf")

    def pf_metric(self, user: int, group: int) -> float:
        return float(self.rates[user, group] / max(self.average_bits[user], 1e-9))

    def mixed_metric(self, user: int, group: int, bias: float) -> float:
        """Rate now relative to the user's usual rate, raised for downloads close to the end."""
        peak = float(self.rates[user, group] / max(self.cell_rate_bps[user], 1e-9))
        return peak / self.time_needed(user) ** bias

    def size_metric(self, user: int, group: int) -> float:
        return float(self.rates[user, group] / self.queue_bits[user])


class Scheduler(ABC):
    def __init__(self, cfg: SchedulerConfig) -> None:
        self.cfg = cfg

    def begin_slot(self, view: SlotView) -> None:  # noqa: B027
        """Update state once per slot. Most schedulers need nothing here."""

    @abstractmethod
    def pick(self, view: SlotView, group: int, candidates: list[int]) -> int:
        """Choose one user from ``candidates``, which is never empty."""


def best(users: Iterable[int], score: dict[int, float]) -> int:
    """Highest score; the lowest user index wins ties."""
    return max(users, key=lambda u: (score[u], -u))
