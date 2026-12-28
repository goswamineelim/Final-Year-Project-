from .base import Scheduler, SlotView, best


class ProportionalFair(Scheduler):
    """Highest current rate relative to the user's own average."""

    def pick(self, view: SlotView, group: int, candidates: list[int]) -> int:
        return best(candidates, {u: view.pf_metric(u, group) for u in candidates})
