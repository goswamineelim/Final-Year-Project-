"""The proposed scheduler: proportional fair among downloads that can finish before landing."""

import math

from ..config import SchedulerConfig
from .base import Scheduler, SlotView, best


class Endurance(Scheduler):
    """Protect a set of downloads that fits in the flight time left; share the rest by PF.

    While every download fits, this is plain PF. Once the drone cannot finish them all, the
    set shrinks to those it can finish.

    Admission walks through users in priority order and keeps those whose time needed still
    fits the budget. ``count`` orders by shortest time and aims at finished users. ``bits``
    orders by file size per second of airtime and aims at useful data.
    """

    def __init__(self, cfg: SchedulerConfig) -> None:
        super().__init__(cfg)
        self.admitted: set[int] = set()
        self.last_admission = -1
        self.known: set[int] = set()

    def begin_slot(self, view: SlotView) -> None:
        limit = math.inf if self.cfg.endgame_s is None else self.cfg.endgame_s
        if view.remaining_s > limit or limit == 0:
            return
        due = view.slot - self.last_admission >= self.cfg.admission_period_slots
        arrived = not self.known.issuperset(view.active)
        if self.last_admission < 0 or due or arrived:
            self.known.update(view.active)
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
        if protected and self.cfg.endgame_order == "peak":
            return best(protected, {u: view.peak_metric(u, group) for u in protected})
        pool = protected or candidates
        return best(pool, {u: view.pf_metric(u, group) for u in pool})
