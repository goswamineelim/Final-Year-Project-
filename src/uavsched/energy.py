"""Drone energy: the battery sets a hard deadline for the radio service."""

import math

import numpy as np
from numpy.typing import NDArray

from .config import EnergyConfig


def hover_power_w(cfg: EnergyConfig) -> float:
    """Hover power P0 + Pi of a rotary-wing UAV (Zeng, Xu, Zhang, eq. 6 with V = 0)."""
    area = math.pi * cfg.rotor_radius_m**2
    blade = (
        cfg.profile_drag / 8 * cfg.air_density * cfg.rotor_solidity * area * cfg.tip_speed_mps**3
    )
    induced = (
        (1 + cfg.induced_correction) * cfg.weight_n**1.5 / math.sqrt(2 * cfg.air_density * area)
    )
    return blade + induced


def total_power_w(cfg: EnergyConfig) -> float:
    return hover_power_w(cfg) + cfg.radio_power_w


def battery_for_service_time(cfg: EnergyConfig, service_s: float) -> float:
    """Battery energy in joules that allows ``service_s`` of hover and keeps the reserve."""
    return total_power_w(cfg) * service_s / (1 - cfg.return_reserve_fraction)


def usable_energy_j(cfg: EnergyConfig, battery_j: float) -> float:
    return battery_j * (1 - cfg.return_reserve_fraction)


def service_slots(cfg: EnergyConfig, battery_j: float, slot_s: float) -> int:
    """Whole slots that fit before the energy left reaches the return reserve."""
    return int(usable_energy_j(cfg, battery_j) / (total_power_w(cfg) * slot_s) + 1e-6)


def energy_trace(cfg: EnergyConfig, battery_j: float, slot_s: float) -> NDArray[np.float64]:
    """Battery energy at the start of each slot, plus the value after the last one."""
    n = service_slots(cfg, battery_j, slot_s)
    return battery_j - np.arange(n + 1) * total_power_w(cfg) * slot_s
