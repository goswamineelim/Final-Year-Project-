from .base import Scheduler, SlotView


class RoundRobin(Scheduler):
    """Give resource-block groups to users in turn."""

    last = -1

    def pick(self, view: SlotView, group: int, candidates: list[int]) -> int:
        later = [u for u in candidates if u > self.last]
        self.last = min(later) if later else min(candidates)
        return self.last
