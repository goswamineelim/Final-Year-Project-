"""One random flight. All schedulers replay the same scenario, so comparisons are paired."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from . import energy
from .channel import Users, draw_users, generate_sinr_trace
from .config import SimConfig
from .phy import Q_OFFSET, LinkTables, build_link_tables, rbg_sizes, slot_fractions
from .traffic import draw_traffic


@dataclass(frozen=True)
class Scenario:
    cfg: SimConfig
    sinr_q: NDArray[np.int8]  # (block, user, group), 0.5 dB levels
    arrival_slot: NDArray[np.int64]
    size_bits: NDArray[np.float64]
    rbg_prbs: NDArray[np.int64]
    slot_share: NDArray[np.float64]
    link: LinkTables
    n_slots: int
    usable_energy_j: float
    power_w: float
    user_rate_bps: NDArray[np.float64]  # whole-cell rate of each user, flight average
    users: Users | None = None


def _battery_j(cfg: SimConfig) -> float:
    if cfg.energy.battery_wh is not None:
        return cfg.energy.battery_wh * 3600
    return energy.battery_for_service_time(cfg.energy, cfg.service_time_s)


def _user_rates_bps(
    cfg: SimConfig, trace: NDArray[np.int8], link: LinkTables
) -> NDArray[np.float64]:
    """Average rate of each user if it had the whole cell."""
    sizes = rbg_sizes(cfg.radio.prbs)
    share = slot_fractions(cfg.radio.tdd_pattern, cfg.radio.special_dl_symbols).mean()
    step = max(1, len(trace) // 2000)
    bits = link.bits_per_prb[trace[::step].astype(np.int64) + Q_OFFSET]
    rates: NDArray[np.float64] = (bits * sizes).sum(axis=2).mean(axis=0) * share / cfg.radio.slot_s
    return rates


def scenario_from_arrays(
    cfg: SimConfig,
    trace: NDArray[np.int8],
    arrivals: NDArray[np.int64],
    sizes: NDArray[np.float64],
    users: Users | None = None,
) -> Scenario:
    link = build_link_tables(cfg.radio)
    battery = _battery_j(cfg)
    return Scenario(
        cfg=cfg,
        sinr_q=trace,
        arrival_slot=arrivals,
        size_bits=sizes,
        rbg_prbs=rbg_sizes(cfg.radio.prbs),
        slot_share=slot_fractions(cfg.radio.tdd_pattern, cfg.radio.special_dl_symbols),
        link=link,
        n_slots=energy.service_slots(cfg.energy, battery, cfg.radio.slot_s),
        usable_energy_j=energy.usable_energy_j(cfg.energy, battery),
        power_w=energy.total_power_w(cfg.energy),
        user_rate_bps=_user_rates_bps(cfg, trace, link),
        users=users,
    )


def build_scenario(cfg: SimConfig, seed: int) -> Scenario:
    """Independent random streams keep, for example, positions fixed when the load changes."""
    place, fade, traffic = (np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(3))
    n_slots = energy.service_slots(cfg.energy, _battery_j(cfg), cfg.radio.slot_s)
    if n_slots < 1:
        raise ValueError("the battery does not cover a single slot")
    blocks = -(-n_slots // cfg.channel.block_slots)
    users = draw_users(cfg, place, cfg.traffic.users)
    trace = generate_sinr_trace(cfg, fade, users.mean_snr_db, users.los, blocks)
    # Equal sharing of resource blocks gives the arithmetic mean of the user rates.
    capacity = float(_user_rates_bps(cfg, trace, build_link_tables(cfg.radio)).mean())
    if capacity <= 0:
        raise ValueError("no user can receive any data in this scenario")
    arrivals, sizes = draw_traffic(
        cfg.traffic,
        traffic,
        n_slots,
        cfg.radio.slot_s,
        capacity * n_slots * cfg.radio.slot_s,
    )
    return scenario_from_arrays(cfg, trace, arrivals, sizes, users)
