"""The proposed scheduler: proportional fair until the battery deadline is close."""

import math

from ..config import SchedulerConfig
from .base import Scheduler, SlotView, best


class Endurance(Scheduler):
    """PF first; in the endgame, protect a set of downloads that fits in the time left.

    Admission walks through users in priority order and keeps those whose time needed still
    fits the budget. ``count`` orders by shortest time and aims at finished users. ``bits``
    orders by file size per second of airtime and aims at useful data.
    """

    def __init__(self, cfg: SchedulerConfig) -> None:
        super().__init__(cfg)
        self.admitted: set[int] = set()
        self.last_admission = -1

    def begin_slot(self, view: SlotView) -> None:
        if view.remaining_s > self.cfg.endgame_s or self.cfg.endgame_s == 0:
            return
        due = view.slot - self.last_admission >= self.cfg.admission_period_slots
        if self.last_admission < 0 or due:
            self.last_admission = view.slot
            self.admitted = self._admit(view)

    def _admit(self, view: SlotView) -> set[int]:
        need = {u: view.time_needed(u) for u in view.active}
        if self.cfg.objective == "count":
            priority = {u: -need[u] for u in need}
        else:
            priority = {u: (view.queue_bits[u] + view.delivered_bits[u]) / need[u] for u in need}
        budget = view.remaining_s * (1 - self.cfg.safety_margin)
        chosen: set[int] = set()
        for u in sorted(need, key=lambda u: (-priority[u], u)):
            if math.isfinite(need[u]) and need[u] <= budget:
                chosen.add(u)
                budget -= need[u]
        return chosen

    def pick(self, view: SlotView, group: int, candidates: list[int]) -> int:
        protected = [u for u in candidates if u in self.admitted]
        if protected and self.cfg.endgame_order == "srpt":
            return best(protected, {u: -view.time_needed(u) for u in protected})
        pool = protected or candidates
        return best(pool, {u: view.pf_metric(u, group) for u in pool})
