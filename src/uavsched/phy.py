"""5G NR link abstraction: SINR to CQI to MCS to bits, from 3GPP TS 38.214 Table 1 values."""

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from .config import RadioConfig

# SINR is stored as int8 in 0.5 dB steps: level q covers [q/2, q/2 + 0.5) dB.
Q_STEP_DB = 0.5
Q_MIN, Q_MAX = -64, 63
Q_OFFSET = -Q_MIN

_CQI = [
    (2, 78), (2, 120), (2, 193), (2, 308), (2, 449), (2, 602), (4, 378), (4, 490),
    (4, 616), (6, 466), (6, 567), (6, 666), (6, 772), (6, 873), (6, 948),
]  # fmt: skip
_MCS = [
    (2, 120), (2, 157), (2, 193), (2, 251), (2, 308), (2, 379), (2, 449), (2, 526),
    (2, 602), (2, 679), (4, 340), (4, 378), (4, 434), (4, 490), (4, 553), (4, 616),
    (4, 658), (6, 438), (6, 466), (6, 517), (6, 567), (6, 616), (6, 666), (6, 719),
    (6, 772), (6, 822), (6, 873), (6, 910), (6, 948),
]  # fmt: skip

CQI_EFF = np.array([0.0] + [m * r / 1024 for m, r in _CQI])
MCS_EFF = np.array([m * r / 1024 for m, r in _MCS])


@dataclass(frozen=True)
class LinkTables:
    """Lookup tables indexed by ``q + Q_OFFSET``."""

    efficiency: NDArray[np.float64]
    bits_per_prb: NDArray[np.float64]
    threshold: NDArray[np.int64]


def rbg_sizes(prbs: int) -> NDArray[np.int64]:
    """Resource-block group sizes, TS 38.214 Table 5.1.2.2.1-1 configuration 1."""
    size = 2 if prbs <= 36 else 4 if prbs <= 72 else 8 if prbs <= 144 else 16
    full, rest = divmod(prbs, size)
    return np.array([size] * full + ([rest] if rest else []), dtype=np.int64)


def slot_fractions(pattern: str, special_dl_symbols: int) -> NDArray[np.float64]:
    """Share of each slot in the TDD pattern that carries downlink data."""
    share = {"D": 1.0, "S": special_dl_symbols / 14, "U": 0.0}
    if not pattern or set(pattern) - share.keys():
        raise ValueError("TDD pattern may only use D, S and U")
    return np.array([share[c] for c in pattern])


def build_link_tables(cfg: RadioConfig) -> LinkTables:
    """Choose the best CQI under the SINR-gap model, then the highest MCS that CQI supports."""
    gap = -math.log(5 * cfg.target_ber) / 1.5
    levels = np.arange(Q_MIN, Q_MAX + 1)
    snr = 10 ** (levels * Q_STEP_DB / 10)
    supported = np.log2(1 + snr / gap)
    cqi = np.searchsorted(CQI_EFF, supported, side="right") - 1
    mcs = np.searchsorted(MCS_EFF, CQI_EFF[cqi] + 1e-9, side="right") - 1
    # CQI 1 lies below MCS 0 in Table 1, so it cannot be scheduled.
    eff = np.where(mcs >= 0, MCS_EFF[np.maximum(mcs, 0)], 0.0)
    _, threshold = np.unique(eff, return_index=True)
    first = threshold[np.searchsorted(np.unique(eff), eff)]
    return LinkTables(eff, 12 * 14 * (1 - cfg.overhead) * eff, first.astype(np.int64))
