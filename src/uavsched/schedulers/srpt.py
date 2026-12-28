from .base import Scheduler, SlotView, best


class ShortestRemainingTime(Scheduler):
    """Serve whoever needs the least time to finish. It knows nothing about the battery."""

    def pick(self, view: SlotView, group: int, candidates: list[int]) -> int:
        return best(candidates, {u: -view.time_needed(u) for u in candidates})


class ChannelAwareSRPT(Scheduler):
    """SRPT decided per resource-block group, so each user is served where it is strong."""

    def pick(self, view: SlotView, group: int, candidates: list[int]) -> int:
        return best(candidates, {u: view.size_metric(u, group) for u in candidates})
