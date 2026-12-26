"""Readable schedulers. ``engine.py`` holds the compiled versions of the same rules."""

from ..config import SchedulerConfig
from .base import Scheduler, SlotView
from .endurance import Endurance
from .max_rate import MaxRate
from .proportional_fair import ProportionalFair
from .round_robin import RoundRobin
from .srpt import ChannelAwareSRPT, ShortestRemainingTime

REGISTRY: dict[str, type[Scheduler]] = {
    "rr": RoundRobin,
    "pf": ProportionalFair,
    "mr": MaxRate,
    "srpt": ShortestRemainingTime,
    "srpt-ca": ChannelAwareSRPT,
    "endurance": Endurance,
}


def make_scheduler(name: str, cfg: SchedulerConfig) -> Scheduler:
    return REGISTRY[name](cfg)


__all__ = ["REGISTRY", "Scheduler", "SlotView", "make_scheduler"]
