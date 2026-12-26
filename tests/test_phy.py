import numpy as np
import pytest

from uavsched.config import RadioConfig
from uavsched.phy import (
    CQI_EFF,
    MCS_EFF,
    Q_OFFSET,
    build_link_tables,
    rbg_sizes,
    slot_fractions,
)


def test_tables_match_published_efficiency_columns():
    assert CQI_EFF[[1, 7, 10, 15]] == pytest.approx([0.1523, 1.4766, 2.7305, 5.5547], abs=1e-4)
    assert MCS_EFF[[0, 9, 10, 16, 17, 28]] == pytest.approx(
        [0.2344, 1.3262, 1.3281, 2.5703, 2.5664, 5.5547], abs=1e-4
    )


def test_106_prbs_make_14_groups():
    sizes = rbg_sizes(106)
    assert list(sizes) == [8] * 13 + [2]
    assert list(rbg_sizes(51)) == [4] * 12 + [3]


def test_link_table_monotone_and_never_above_shannon():
    lt = build_link_tables(RadioConfig())
    q = np.arange(lt.bits_per_prb.size)
    snr = 10 ** ((q - Q_OFFSET) / 2 / 10)
    assert np.all(np.diff(lt.bits_per_prb) >= 0)
    assert np.all(lt.efficiency <= np.log2(1 + snr) + 1e-12)
    assert lt.efficiency[0] == 0 and lt.efficiency[-1] == pytest.approx(948 * 6 / 1024)
    # decoding threshold is the lowest level that selects the same rate
    assert np.all(lt.threshold <= q)
    assert np.allclose(lt.bits_per_prb[lt.threshold], lt.bits_per_prb)


def test_peak_bits_per_prb_hand_calculation():
    lt = build_link_tables(RadioConfig())
    assert lt.bits_per_prb[-1] == pytest.approx(12 * 14 * 0.86 * 948 * 6 / 1024)


def test_tdd_pattern():
    assert slot_fractions("DDDSU", 10) == pytest.approx([1, 1, 1, 10 / 14, 0])
    with pytest.raises(ValueError):
        slot_fractions("DXU", 10)
