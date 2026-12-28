from .base import Scheduler, SlotView, best


class MaxRate(Scheduler):
    """Highest current rate, whatever the consequences for weak users."""

    def pick(self, view: SlotView, group: int, candidates: list[int]) -> int:
        return best(candidates, {u: float(view.rates[u, group]) for u in candidates})
