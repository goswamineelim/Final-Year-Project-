"""Small hand-made scenarios with a flat, known channel."""

import numpy as np

from uavsched.config import SimConfig
from uavsched.scenario import Scenario, scenario_from_arrays


def flat_scenario(
    sizes_bits, *, snr_db=20.0, service_s=2.0, arrivals=None, scheduler=None, cfg_extra=None
) -> Scenario:
    """All users keep a constant SINR, so CQI is always right and nothing is lost."""
    n = len(sizes_bits)
    data = {
        "service_time_s": service_s,
        "radio": {"tdd_pattern": "D", "olla_step_db": 0.0},
        "traffic": {"users": n},
        "scheduler": scheduler or {},
    } | (cfg_extra or {})
    cfg = SimConfig.model_validate(data)
    slots = round(service_s / cfg.radio.slot_s)
    blocks = -(-slots // cfg.channel.block_slots)
    snr = np.broadcast_to(np.asarray(snr_db, dtype=float), (n,))
    sinr = np.floor(snr * 2).astype(np.int8)
    trace = np.broadcast_to(sinr[None, :, None], (blocks, n, 14)).copy()
    arr = np.zeros(n, dtype=np.int64) if arrivals is None else np.asarray(arrivals, dtype=np.int64)
    return scenario_from_arrays(cfg, trace, arr, np.asarray(sizes_bits, dtype=float))


def cell_bits(sc: Scenario, user: int = 0) -> float:
    """Bits one user could receive if it had every resource block for the whole flight."""
    q = int(sc.sinr_q[0, user, 0]) + 64
    return float(sc.link.bits_per_prb[q] * sc.rbg_prbs.sum() * sc.slot_share.mean() * sc.n_slots)
