"""Validated simulation settings. Every field has a default, so a YAML file lists only changes."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EnergyConfig(_Base):
    """Rotary-wing parameters: arXiv:1804.02238 (Zeng, Xu, Zhang), Table I."""

    weight_n: float = Field(100.0, gt=0)
    air_density: float = Field(1.225, gt=0)
    rotor_radius_m: float = Field(0.5, gt=0)
    rotor_solidity: float = Field(0.05, gt=0)
    tip_speed_mps: float = Field(200.0, gt=0)
    profile_drag: float = Field(0.012, gt=0)
    induced_correction: float = Field(0.1, ge=0)
    radio_power_w: float = Field(50.0, ge=0, description="Constant payload power, Pc in the paper")
    return_reserve_fraction: float = Field(0.1, ge=0, lt=1)
    battery_wh: float | None = Field(None, gt=0, description="Overrides service_time_s when set")


class RadioConfig(_Base):
    carrier_ghz: float = Field(3.5, ge=0.5, le=7.0)
    numerology: int = Field(1, ge=0, le=2)
    prbs: int = Field(106, ge=1, le=273, description="106 PRBs = 40 MHz at 30 kHz")
    tdd_pattern: str = "DDDSU"
    special_dl_symbols: int = Field(10, ge=0, le=14)
    overhead: float = Field(0.14, ge=0, lt=1, description="TS 38.306 FR1 downlink overhead")
    tx_power_dbm: float = 37.0
    gnb_antenna_gain_dbi: float = 5.0
    ue_noise_figure_db: float = 9.0
    target_ber: float = Field(5e-5, gt=0, lt=0.2, description="Sets the gap to Shannon capacity")
    olla_step_db: float = Field(0.1, ge=0, description="Back-off per fully lost slot")
    target_bler: float = Field(0.1, gt=0, lt=1)

    @property
    def slot_s(self) -> float:
        return 1e-3 / 2**self.numerology

    @property
    def prb_hz(self) -> float:
        return 12 * 15e3 * 2**self.numerology


class ChannelConfig(_Base):
    altitude_m: float = Field(100.0, ge=10, le=150, description="RMa validity range")
    ue_height_m: float = Field(1.5, ge=1, le=10)
    cell_radius_m: float = Field(1000.0, gt=0, le=10_000)
    min_distance_m: float = Field(10.0, ge=10)
    shadowing: bool = True
    fading: bool = True
    los_model: Literal["rma", "elevation"] = Field(
        "rma", description="elevation: Al-Hourani suburban model, which depends on altitude"
    )
    ue_speed_mps: float = Field(0.83, ge=0)
    delay_spread_ns: float = Field(37.0, ge=0)
    rician_k_db: float = 7.0
    block_slots: int = Field(20, ge=1, description="Channel and CQI update period")
    cqi_delay_blocks: int = Field(1, ge=0)


class TrafficConfig(_Base):
    users: int = Field(30, ge=1, le=500)
    load: float = Field(1.0, gt=0, description="Offered bits / equal-share cell rate")
    mean_size_mb: float | None = Field(None, gt=0, description="Overrides load when set")
    size_cv: float = Field(1.0, ge=0, description="Coefficient of variation of file size")
    arrival_window: float = Field(0.8, ge=0, le=1, description="Arrivals fall in this part of T")
    arrival_window_s: float | None = Field(None, ge=0, description="Overrides arrival_window")


class SchedulerConfig(_Base):
    pf_window_slots: float = Field(100.0, gt=1)
    endgame_s: float | None = Field(
        None, ge=0, description="Protect downloads only in the last N seconds; None = always"
    )
    admission_period_slots: int = Field(200, ge=1)
    safety_margin: float = Field(0.05, ge=0, lt=1)
    battery_estimate_error: float = Field(
        0.0, gt=-1, description="Relative error in the usable energy the scheduler believes in"
    )
    rate_smoothing: float = Field(0.02, gt=0, le=1)
    objective: Literal["count", "bits"] = "count"
    protected_order: Literal["mixed", "pf", "srpt"] = "mixed"
    finish_bias: float = Field(
        0.25, ge=0, le=1, description="mixed order: 0 rides channel peaks, 1 is channel-aware SRPT"
    )
    leftover_order: Literal["srpt-ca", "pf"] = "srpt-ca"


class SimConfig(_Base):
    service_time_s: float = Field(1200.0, gt=0)
    energy: EnergyConfig = EnergyConfig()
    radio: RadioConfig = RadioConfig()
    channel: ChannelConfig = ChannelConfig()
    traffic: TrafficConfig = TrafficConfig()
    scheduler: SchedulerConfig = SchedulerConfig()

    @model_validator(mode="after")
    def _check(self) -> "SimConfig":
        if self.channel.min_distance_m >= self.channel.cell_radius_m:
            raise ValueError("min_distance_m must be below cell_radius_m")
        return self

    def with_value(self, dotted: str, value: object) -> "SimConfig":
        """Copy with one field changed, for example ``with_value("traffic.load", 1.2)``."""
        data = self.model_dump()
        node = data
        *parents, leaf = dotted.split(".")
        for key in parents:
            node = node[key]
        if leaf not in node:
            raise KeyError(dotted)
        node[leaf] = value
        return SimConfig.model_validate(data)


def load_config(path: str | Path) -> SimConfig:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return SimConfig.model_validate(data)
