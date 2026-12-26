import math

import numpy as np
import pytest

from uavsched.config import EnergyConfig, SimConfig
from uavsched.energy import battery_for_service_time, energy_trace, hover_power_w, service_slots


def test_hover_power_matches_hand_calculation():
    # P0 = delta/8 rho s A Utip^3 ; Pi = (1+k) W^1.5 / sqrt(2 rho A), Zeng et al. Table I values
    area = math.pi * 0.5**2
    p0 = 0.012 / 8 * 1.225 * 0.05 * area * 200**3
    pi = 1.1 * 100**1.5 / math.sqrt(2 * 1.225 * area)
    assert p0 == pytest.approx(577.27, abs=0.01)
    assert pi == pytest.approx(792.98, abs=0.01)
    assert hover_power_w(EnergyConfig()) == pytest.approx(p0 + pi)


def test_heavier_drone_needs_more_power():
    assert hover_power_w(EnergyConfig(weight_n=150)) > hover_power_w(EnergyConfig(weight_n=100))


def test_battery_sized_for_service_time_round_trips():
    cfg = EnergyConfig(return_reserve_fraction=0.1)
    battery = battery_for_service_time(cfg, 1200.0)
    assert battery * 0.9 == pytest.approx((hover_power_w(cfg) + cfg.radio_power_w) * 1200)
    assert service_slots(cfg, battery, 0.0005) == 2_400_000


def test_energy_never_rises_and_ends_at_reserve():
    cfg = EnergyConfig()
    battery = battery_for_service_time(cfg, 10.0)
    trace = energy_trace(cfg, battery, 0.0005)
    assert trace[0] == battery
    assert np.all(np.diff(trace) < 0)
    assert trace[-1] == pytest.approx(battery * cfg.return_reserve_fraction)


def test_config_rejects_bad_values():
    with pytest.raises(ValueError):
        SimConfig.model_validate({"energy": {"weight_n": -1}})
    with pytest.raises(ValueError):
        SimConfig.model_validate({"unknown_key": 1})
