from .base import Scheduler, SlotView, best


class ShortestRemainingTime(Scheduler):
    """Serve whoever needs the least time to finish. It knows nothing about the battery."""

    def pick(self, view: SlotView, group: int, candidates: list[int]) -> int:
        return best(candidates, {u: -view.time_needed(u) for u in candidates})
