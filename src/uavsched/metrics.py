"""Per-flight metrics and confidence intervals across seeds."""

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy import stats

from .reference import Result
from .scenario import Scenario


def jain_index(x: NDArray[np.float64]) -> float:
    square = float((x**2).sum())
    return float(x.sum() ** 2 / (len(x) * square)) if square > 0 else 0.0


def summarize(sc: Scenario, res: Result) -> dict[str, float]:
    """Throughput is measured from a user's arrival until it finishes or the drone leaves."""
    done = res.completion_slot >= 0
    slot_s = sc.cfg.radio.slot_s
    end = np.where(done, res.completion_slot + 1, sc.n_slots)
    throughput = res.delivered_bits / ((end - sc.arrival_slot) * slot_s)
    energy = sc.n_slots * slot_s * sc.power_w
    useful = float(sc.size_bits[done].sum())
    raw = float(res.delivered_bits.sum())
    return {
        "completed": float(done.sum()),
        "completed_share": float(done.mean()),
        "useful_bits": useful,
        "useful_bits_per_joule": useful / energy,
        "raw_bits_per_joule": raw / energy,
        "unfinished_bits_share": 1 - useful / raw if raw > 0 else 0.0,
        # Whole-cell time needed for every file, relative to the flight; above 1 is overload.
        "airtime_load": float(
            (sc.size_bits / np.maximum(sc.user_rate_bps, 1e3)).sum() / (sc.n_slots * slot_s)
        ),
        "jain": jain_index(throughput),
        "mean_throughput_bps": float(throughput.mean()),
        "p5_throughput_bps": float(np.percentile(throughput, 5)),
        "nack_rate": res.nacks / res.blocks_sent if res.blocks_sent else 0.0,
        "energy_j": energy,
    }


def mean_ci(values: ArrayLike, level: float = 0.95) -> tuple[float, float]:
    """Mean and half-width of the Student-t confidence interval."""
    x = np.asarray(values, dtype=float)
    if len(x) < 2:
        return float(x.mean()), float("nan")
    half = stats.t.ppf((1 + level) / 2, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))
    return float(x.mean()), float(half)
