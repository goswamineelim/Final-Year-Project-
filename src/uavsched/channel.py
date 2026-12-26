"""Air-to-ground channel: 3GPP TR 38.901 RMa path loss, shadowing and correlated fading."""

import math
from dataclasses import dataclass

import numpy as np
from numba import njit
from numpy.typing import NDArray
from scipy.special import j0

from .config import SimConfig
from .phy import Q_MAX, Q_MIN, Q_STEP_DB, rbg_sizes

FloatArray = NDArray[np.float64]
BoolArray = NDArray[np.bool_]

_C = 299_792_458.0
_BUILDING_HEIGHT_M = 5.0
_STREET_WIDTH_M = 20.0


@dataclass(frozen=True)
class Users:
    distance_m: FloatArray
    los: BoolArray
    shadow_db: FloatArray
    mean_snr_db: FloatArray


def _pl1(d3d: FloatArray | float, fc_ghz: float) -> FloatArray:
    a = _BUILDING_HEIGHT_M**1.72
    out: FloatArray = np.asarray(
        20 * np.log10(40 * math.pi * d3d * fc_ghz / 3)
        + min(0.03 * a, 10) * np.log10(d3d)
        - min(0.044 * a, 14.77)
        + 0.002 * math.log10(_BUILDING_HEIGHT_M) * d3d
    )
    return out


def rma_path_loss_db(
    d2d: FloatArray, los: BoolArray, h_bs: float, h_ut: float, fc_ghz: float
) -> FloatArray:
    """RMa path loss. The standard covers base-station heights of 10 to 150 m."""
    if not (10 <= h_bs <= 150 and 1 <= h_ut <= 10):
        raise ValueError("RMa needs 10 <= h_bs <= 150 m and 1 <= h_ut <= 10 m")
    d3d = np.hypot(d2d, h_bs - h_ut)
    d_bp = 2 * math.pi * h_bs * h_ut * fc_ghz * 1e9 / _C
    pl_los = np.where(
        d2d <= d_bp, _pl1(d3d, fc_ghz), _pl1(d_bp, fc_ghz) + 40 * np.log10(d3d / d_bp)
    )
    pl_nlos = (
        161.04
        - 7.1 * math.log10(_STREET_WIDTH_M)
        + 7.5 * math.log10(_BUILDING_HEIGHT_M)
        - (24.37 - 3.7 * (_BUILDING_HEIGHT_M / h_bs) ** 2) * math.log10(h_bs)
        + (43.42 - 3.1 * math.log10(h_bs)) * (np.log10(d3d) - 3)
        + 20 * math.log10(fc_ghz)
        - (3.2 * math.log10(11.75 * h_ut) ** 2 - 4.97)
    )
    return np.where(los, pl_los, np.maximum(pl_los, pl_nlos))


def rma_los_probability(d2d: FloatArray) -> FloatArray:
    return np.where(d2d <= 10, 1.0, np.exp(-(d2d - 10) / 1000))


def elevation_los_probability(d2d: FloatArray, h_bs: float, h_ut: float) -> FloatArray:
    """Al-Hourani et al. (2014) air-to-ground LOS probability, suburban parameters."""
    a, b = 4.88, 0.43
    angle = np.degrees(np.arctan2(h_bs - h_ut, d2d))
    out: FloatArray = 1 / (1 + a * np.exp(-b * (angle - a)))
    return out


def mean_snr_db(cfg: SimConfig, d2d: FloatArray, los: BoolArray, shadow: FloatArray) -> FloatArray:
    r = cfg.radio
    loss = rma_path_loss_db(
        d2d, los, cfg.channel.altitude_m, cfg.channel.ue_height_m, r.carrier_ghz
    )
    noise_dbm = -174 + 10 * math.log10(r.prbs * r.prb_hz) + r.ue_noise_figure_db
    return r.tx_power_dbm + r.gnb_antenna_gain_dbi - loss - shadow - noise_dbm


def draw_users(cfg: SimConfig, rng: np.random.Generator, n: int) -> Users:
    """Uniform positions in the cell; line of sight and shadowing stay fixed for the flight."""
    ch = cfg.channel
    d2d = np.sqrt(rng.uniform(ch.min_distance_m**2, ch.cell_radius_m**2, n))
    if ch.los_model == "rma":
        p_los = rma_los_probability(d2d)
    else:
        p_los = elevation_los_probability(d2d, ch.altitude_m, ch.ue_height_m)
    los = rng.random(n) < p_los
    shadow = rng.standard_normal(n) * np.where(los, 4.0, 8.0) * ch.shadowing
    return Users(d2d, los, shadow, mean_snr_db(cfg, d2d, los, shadow))


@njit(cache=True)
def _fading_trace(
    rng: np.random.Generator,
    snr_lin: FloatArray,
    los_amp: FloatArray,
    nlos_amp: FloatArray,
    rho_t: float,
    rho_f: float,
    out: NDArray[np.int8],
) -> None:
    blocks, users, groups = out.shape
    re = np.zeros((users, groups))
    im = np.zeros((users, groups))
    fresh_t = math.sqrt(1 - rho_t**2)
    fresh_f = math.sqrt(1 - rho_f**2)
    root_half = math.sqrt(0.5)
    for b in range(blocks):
        keep = rho_t if b else 0.0
        add = (fresh_t if b else 1.0) * root_half
        for i in range(users):
            er = rng.standard_normal()
            ei = rng.standard_normal()
            for g in range(groups):
                if g:
                    er = rho_f * er + fresh_f * rng.standard_normal()
                    ei = rho_f * ei + fresh_f * rng.standard_normal()
                re[i, g] = keep * re[i, g] + add * er
                im[i, g] = keep * im[i, g] + add * ei
                x = los_amp[i] + nlos_amp[i] * re[i, g]
                y = nlos_amp[i] * im[i, g]
                db = 10 * math.log10(max(snr_lin[i] * (x * x + y * y), 1e-12))
                out[b, i, g] = int(min(max(math.floor(db / Q_STEP_DB), Q_MIN), Q_MAX))


def generate_sinr_trace(
    cfg: SimConfig, rng: np.random.Generator, snr_db: FloatArray, los: BoolArray, blocks: int
) -> NDArray[np.int8]:
    """SINR per (block, user, resource-block group), rounded down to 0.5 dB steps."""
    ch, r = cfg.channel, cfg.radio
    groups = len(rbg_sizes(r.prbs))
    if not ch.fading:
        q = np.clip(np.floor(snr_db / Q_STEP_DB), Q_MIN, Q_MAX).astype(np.int8)
        return np.broadcast_to(q[None, :, None], (blocks, len(q), groups)).copy()
    doppler = ch.ue_speed_mps * r.carrier_ghz * 1e9 / _C
    rho_t = max(float(j0(2 * math.pi * doppler * ch.block_slots * r.slot_s)), 0.0)
    spacing = float(rbg_sizes(r.prbs)[0]) * r.prb_hz
    rho_f = 1 / math.sqrt(1 + (2 * math.pi * spacing * ch.delay_spread_ns * 1e-9) ** 2)
    k = np.where(los, 10 ** (ch.rician_k_db / 10), 0.0)
    out = np.empty((blocks, len(snr_db), groups), dtype=np.int8)
    _fading_trace(
        rng, 10 ** (snr_db / 10), np.sqrt(k / (k + 1)), np.sqrt(1 / (k + 1)), rho_t, rho_f, out
    )
    return out
