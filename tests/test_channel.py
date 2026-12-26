import math

import numpy as np
import pytest

from uavsched.channel import (
    draw_users,
    elevation_los_probability,
    generate_sinr_trace,
    mean_snr_db,
    rma_los_probability,
    rma_path_loss_db,
)
from uavsched.config import SimConfig


def test_rma_los_hand_calculation():
    # h=5 m: 0.03 h^1.72 = 0.4778, 0.044 h^1.72 = 0.7008
    d3d = math.hypot(500, 98.5)
    a = 5**1.72
    want = (
        20 * math.log10(40 * math.pi * d3d * 3.5 / 3)
        + 0.03 * a * math.log10(d3d)
        - 0.044 * a
        + 0.002 * math.log10(5) * d3d
    )
    got = rma_path_loss_db(np.array([500.0]), np.array([True]), 100.0, 1.5, 3.5)[0]
    assert got == pytest.approx(want)
    assert 97 < got < 101


def test_nlos_never_better_than_los():
    d = np.linspace(10, 3000, 200)
    los = rma_path_loss_db(d, np.ones(200, bool), 100, 1.5, 3.5)
    nlos = rma_path_loss_db(d, np.zeros(200, bool), 100, 1.5, 3.5)
    assert np.all(nlos >= los)
    assert np.all(np.diff(los) > 0)


def test_height_outside_rma_range_rejected():
    with pytest.raises(ValueError):
        rma_path_loss_db(np.array([100.0]), np.array([True]), 200, 1.5, 3.5)


def test_los_probability():
    p = rma_los_probability(np.array([5.0, 10.0, 1010.0]))
    assert p == pytest.approx([1, 1, math.exp(-1)])


def test_users_inside_cell():
    cfg = SimConfig()
    users = draw_users(cfg, np.random.default_rng(1), 500)
    assert users.distance_m.min() >= cfg.channel.min_distance_m
    assert users.distance_m.max() <= cfg.channel.cell_radius_m


def test_fading_has_unit_mean_power_and_is_reproducible():
    cfg = SimConfig()
    snr = np.array([10.0, 10.0])
    los = np.array([True, False])
    a = generate_sinr_trace(cfg, np.random.default_rng(3), snr, los, 40_000)
    b = generate_sinr_trace(cfg, np.random.default_rng(3), snr, los, 40_000)
    assert np.array_equal(a, b)
    power = 10 ** ((a.astype(float) / 2 + 0.25 - 10) / 10)
    assert power.mean(axis=(0, 2)) == pytest.approx([1, 1], abs=0.05)
    # Rician (LOS) fades less than Rayleigh
    assert power[:, 0].std() < power[:, 1].std()


def test_no_fading_gives_constant_trace():
    cfg = SimConfig.model_validate({"channel": {"fading": False}})
    t = generate_sinr_trace(cfg, np.random.default_rng(0), np.array([7.3]), np.array([True]), 5)
    assert np.all(t == 14)  # floor(7.3 / 0.5)


def test_snr_falls_with_distance():
    cfg = SimConfig()
    d = np.array([100.0, 900.0])
    s = mean_snr_db(cfg, d, np.array([True, True]), np.zeros(2))
    assert s[0] > s[1]


def test_rma_nlos_hand_calculation():
    # d3D = 1000 m removes the distance term; the rest is worked out by hand:
    # 161.04 - 9.237 + 5.242 - 48.721 + 10.881 - 0.049 = 119.16 dB
    d2d = math.sqrt(1000**2 - 98.5**2)
    got = rma_path_loss_db(np.array([d2d]), np.array([False]), 100, 1.5, 3.5)[0]
    assert got == pytest.approx(119.16, abs=0.05)


def test_elevation_los_model_rises_with_altitude():
    d = np.array([500.0])
    p = [elevation_los_probability(d, h, 1.5)[0] for h in (50, 100, 150)]
    assert p[0] < p[1] < p[2] <= 1
    # 45 degrees, suburban: 1 / (1 + 4.88 exp(-0.43 (45 - 4.88)))
    assert elevation_los_probability(np.array([98.5]), 100, 1.5)[0] == pytest.approx(1, abs=1e-5)


def test_fading_correlation_in_time_and_frequency():
    cfg = SimConfig()
    t = generate_sinr_trace(
        cfg, np.random.default_rng(1), np.array([10.0]), np.array([False]), 60_000
    )
    p = 10 ** (t[:, 0].astype(float) / 20)
    # The power correlation of Rayleigh fading is the squared amplitude correlation.
    rho_t = 0.908  # J0(2 pi * 9.69 Hz * 10 ms)
    assert np.corrcoef(p[1:, 0], p[:-1, 0])[0, 1] == pytest.approx(rho_t**2, abs=0.03)
    rho_f2 = 1 / (1 + (2 * math.pi * 8 * 360e3 * 37e-9) ** 2)
    assert np.corrcoef(p[:, 0], p[:, 1])[0, 1] == pytest.approx(rho_f2, abs=0.03)
