import numpy as np
import pytest

from tests.helpers import cell_bits, flat_scenario
from uavsched.bound import offline_bound
from uavsched.config import SimConfig
from uavsched.engine import SCHEDULERS, simulate
from uavsched.metrics import summarize
from uavsched.reference import simulate_reference
from uavsched.scenario import build_scenario

SHORT = SimConfig.model_validate(
    {
        "service_time_s": 3.0,
        "traffic": {"users": 8, "load": 1.3},
        "scheduler": {"endgame_s": 1.5, "admission_period_slots": 40},
    }
)
PF_SHARING = {"protected_order": "pf", "leftover_order": "pf"}


def ten_user_scenario(**kw):
    """Ten equal downloads, and time to send only six of them plus a little slack."""
    probe = flat_scenario([1.0] * 10)
    return flat_scenario([cell_bits(probe) / 6.4] * 10, **kw)


def test_ten_user_example_pf_finishes_none_ours_six():
    sc = ten_user_scenario(scheduler={"endgame_s": 2.0, "admission_period_slots": 20})
    pf = simulate(sc, "pf")
    ours = simulate(sc, "endurance")
    assert (pf.completion_slot >= 0).sum() == 0
    assert (ours.completion_slot >= 0).sum() == 6
    # Same radio, same data sent: only its usefulness changes.
    assert pf.delivered_bits.sum() == pytest.approx(ours.delivered_bits.sum(), rel=0.01)


@pytest.mark.parametrize("name", SCHEDULERS)
@pytest.mark.parametrize("seed", [0, 1])
def test_compiled_engine_matches_plain_python(name, seed):
    sc = build_scenario(SHORT, seed)
    fast, slow = simulate(sc, name), simulate_reference(sc, name)
    assert np.array_equal(fast.completion_slot, slow.completion_slot)
    np.testing.assert_allclose(fast.delivered_bits, slow.delivered_bits, rtol=1e-9)
    assert fast.prbs_used == slow.prbs_used and fast.nacks == slow.nacks


@pytest.mark.parametrize("order", ["mixed", "pf", "srpt"])
@pytest.mark.parametrize("leftover", ["srpt-ca", "pf"])
@pytest.mark.parametrize("objective", ["count", "bits"])
def test_endurance_options_match_reference(order, leftover, objective):
    cfg = SHORT.with_value("scheduler.protected_order", order)
    cfg = cfg.with_value("scheduler.leftover_order", leftover)
    sc = build_scenario(cfg.with_value("scheduler.objective", objective), 5)
    fast, slow = simulate(sc, "endurance"), simulate_reference(sc, "endurance")
    assert np.array_equal(fast.completion_slot, slow.completion_slot)
    np.testing.assert_allclose(fast.delivered_bits, slow.delivered_bits, rtol=1e-9)


@pytest.mark.parametrize("leftover", ["pf", "srpt-ca"])
def test_without_protection_everyone_gets_the_leftover_order(leftover):
    cfg = SHORT.with_value("scheduler.endgame_s", 0.0)
    sc = build_scenario(cfg.with_value("scheduler.leftover_order", leftover), 3)
    a, b = simulate(sc, "endurance"), simulate(sc, leftover)
    assert np.array_equal(a.completion_slot, b.completion_slot)
    assert np.array_equal(a.delivered_bits, b.delivered_bits)


@pytest.mark.parametrize("name", SCHEDULERS)
def test_resource_and_queue_limits(name):
    sc = build_scenario(SHORT, 2)
    res = simulate_reference(sc, name, log=True)
    assert res.log is not None
    for slot, groups in res.log:
        assert groups.shape == (len(sc.rbg_prbs),)  # one owner at most per group
        owners = groups[groups >= 0]
        assert np.all(sc.arrival_slot[owners] <= slot)
        assert sc.slot_share[slot % len(sc.slot_share)] > 0
    assert np.all(res.delivered_bits <= sc.size_bits + 1e-6)
    done = res.completion_slot >= 0
    assert np.allclose(res.delivered_bits[done], sc.size_bits[done])
    assert np.all(res.completion_slot[done] >= sc.arrival_slot[done])


def test_same_seed_same_result_and_shared_channel():
    a, b = build_scenario(SHORT, 7), build_scenario(SHORT, 7)
    assert np.array_equal(a.sinr_q, b.sinr_q) and np.array_equal(a.size_bits, b.size_bits)
    assert np.array_equal(simulate(a, "pf").delivered_bits, simulate(b, "pf").delivered_bits)
    assert not np.array_equal(a.size_bits, build_scenario(SHORT, 8).size_bits)


def test_pf_shares_time_equally_on_a_flat_channel():
    sc = flat_scenario([1e12, 1e12], snr_db=[25.0, 5.0])
    d = simulate(sc, "pf").delivered_bits
    full = np.array([cell_bits(sc, 0), cell_bits(sc, 1)])
    assert d / full == pytest.approx([0.5, 0.5], abs=0.03)


def test_max_rate_starves_the_weak_user():
    d = simulate(flat_scenario([1e12, 1e12], snr_db=[25.0, 5.0]), "mr").delivered_bits
    assert d[1] == 0 and d[0] > 0


def test_round_robin_gives_equal_resource_blocks():
    sc = flat_scenario([1e12] * 7)
    d = simulate(sc, "rr").delivered_bits
    assert d == pytest.approx(np.full(7, d.mean()), rel=0.02)


def test_srpt_serves_shortest_first():
    sc = flat_scenario([3e7, 1e7, 2e7])
    c = simulate(sc, "srpt").completion_slot
    assert 0 <= c[1] < c[2] < c[0]


@pytest.mark.parametrize("objective", ["count", "bits"])
def test_offline_bound_holds_for_every_scheduler(objective):
    for seed in range(4):
        sc = build_scenario(SHORT, seed)
        bound = offline_bound(sc, objective)
        for name in SCHEDULERS:
            m = summarize(sc, simulate(sc, name))
            got = m["completed"] if objective == "count" else m["useful_bits"]
            assert got <= bound * (1 + 1e-9)


def test_offline_bound_is_tight_on_a_flat_channel():
    assert offline_bound(ten_user_scenario(), "count") == pytest.approx(6.4, abs=0.1)


def test_metrics_by_hand():
    sc = flat_scenario([1e6, 1e15], arrivals=[0, 1000])
    res = simulate(sc, "srpt")
    m = summarize(sc, res)
    assert m["completed"] == 1 and m["completed_share"] == 0.5
    assert m["useful_bits"] == 1e6
    assert m["useful_bits_per_joule"] == pytest.approx(1e6 / m["energy_j"])
    assert m["energy_j"] == pytest.approx(1420.25 * 2.0, rel=1e-4)
    t0 = 1e6 / ((res.completion_slot[0] + 1) * 0.0005)
    t1 = res.delivered_bits[1] / 1.5
    assert m["mean_throughput_bps"] == pytest.approx((t0 + t1) / 2)
    assert m["jain"] == pytest.approx((t0 + t1) ** 2 / (2 * (t0**2 + t1**2)))


def test_missing_scheduler_name_is_reported():
    with pytest.raises(ValueError, match="unknown scheduler"):
        simulate(flat_scenario([1e6]), "nope")


@pytest.mark.parametrize("name", ["pf", "mr", "endurance"])
def test_link_adaptation_keeps_losses_near_the_target(name):
    sc = build_scenario(SimConfig(service_time_s=60.0), 0)
    assert 0.05 < summarize(sc, simulate(sc, name))["nack_rate"] < 0.15


def test_default_rule_solves_the_ten_user_example():
    sc = ten_user_scenario()
    assert sc.cfg.scheduler.endgame_s is None
    assert (simulate(sc, "endurance").completion_slot >= 0).sum() == 6


def test_pf_sharing_is_plain_pf_while_every_download_fits():
    sc = flat_scenario([1e6] * 5, service_s=4.0, scheduler=PF_SHARING)
    a, b = simulate(sc, "endurance"), simulate(sc, "pf")
    assert np.array_equal(a.completion_slot, b.completion_slot)


def test_fixed_traffic_does_not_grow_with_the_battery():
    base = SimConfig.model_validate(
        {"traffic": {"users": 5, "mean_size_mb": 2, "arrival_window_s": 1.0}}
    )
    small = build_scenario(base.with_value("energy.battery_wh", 1.0), 0)
    large = build_scenario(base.with_value("energy.battery_wh", 2.0), 0)
    assert large.n_slots == pytest.approx(2 * small.n_slots, abs=2)
    assert np.array_equal(small.size_bits, large.size_bits)
    assert np.array_equal(small.arrival_slot, large.arrival_slot)
    with pytest.raises(ValueError, match="after the drone"):
        build_scenario(base.with_value("service_time_s", 0.5), 0)


def test_channel_aware_srpt_uses_each_users_good_groups():
    """Two equal jobs, each strong on half the band: a channel-aware rule uses both halves."""
    sc = flat_scenario([5e7, 5e7], snr_db=5.0)
    sc.sinr_q[:, 0, :7] = 50
    sc.sinr_q[:, 1, 7:] = 50
    blind, aware = simulate(sc, "srpt"), simulate(sc, "srpt-ca")
    assert aware.completion_slot.max() < blind.completion_slot.max()


@pytest.mark.parametrize("name", SCHEDULERS)
def test_shipped_defaults_match_reference(name):
    sc = build_scenario(SimConfig(service_time_s=2.0), 11)
    fast, slow = simulate(sc, name), simulate_reference(sc, name)
    assert np.array_equal(fast.completion_slot, slow.completion_slot)
    np.testing.assert_allclose(fast.delivered_bits, slow.delivered_bits, rtol=1e-9)


@pytest.mark.parametrize("error", [-0.3, 0.5])
def test_battery_error_matches_reference_and_changes_decisions(error):
    base = SHORT.with_value("scheduler.endgame_s", None)
    cfg = base.with_value("scheduler.battery_estimate_error", error)
    sc = build_scenario(cfg, 1)
    fast, slow = simulate(sc, "endurance"), simulate_reference(sc, "endurance")
    np.testing.assert_allclose(fast.delivered_bits, slow.delivered_bits, rtol=1e-9)
    exact = simulate(build_scenario(base, 1), "endurance")
    assert not np.array_equal(fast.delivered_bits, exact.delivered_bits)


def test_pf_sharing_is_plain_pf_with_staggered_arrivals_that_all_fit():
    cfg = SimConfig.model_validate(
        {"service_time_s": 5.0, "traffic": {"load": 0.02}, "scheduler": PF_SHARING}
    )
    for seed in range(5):
        sc = build_scenario(cfg, seed)
        a, b = simulate(sc, "endurance"), simulate(sc, "pf")
        if (b.completion_slot >= 0).all():
            assert np.array_equal(a.completion_slot, b.completion_slot)


def test_resources_never_exceed_the_band():
    sc = build_scenario(SHORT, 4)
    dl_slots = np.count_nonzero(sc.slot_share[np.arange(sc.n_slots) % 5])
    for name in SCHEDULERS:
        assert simulate(sc, name).prbs_used <= dl_slots * 106


def test_airtime_load_by_hand():
    sc = flat_scenario([1e6, 3e6])
    want = 4e6 / cell_bits(sc)
    assert summarize(sc, simulate(sc, "pf"))["airtime_load"] == pytest.approx(want)


def test_full_finish_bias_is_channel_aware_srpt_while_every_download_fits():
    """rate / usual rate / (queue / usual rate) = rate / queue, the channel-aware SRPT score."""
    sc = flat_scenario([1e6, 3e6, 2e6], service_s=4.0, scheduler={"finish_bias": 1.0})
    a, b = simulate(sc, "endurance"), simulate(sc, "srpt-ca")
    assert (b.completion_slot >= 0).all()
    assert np.array_equal(a.completion_slot, b.completion_slot)


def test_finish_bias_closes_short_downloads_sooner():
    sizes = [1e7, 2e7, 3e7, 4e7]
    ours = flat_scenario(sizes, service_s=4.0)
    shared = flat_scenario(sizes, service_s=4.0, scheduler=PF_SHARING)
    a, b = simulate(ours, "endurance"), simulate(shared, "endurance")
    assert (a.completion_slot >= 0).all() and (b.completion_slot >= 0).all()
    assert a.completion_slot.mean() < b.completion_slot.mean()


def test_battery_that_reads_empty_falls_back_to_channel_aware_srpt():
    base = SHORT.with_value("scheduler.endgame_s", None)
    sc = build_scenario(base.with_value("scheduler.battery_estimate_error", -0.9999), 1)
    a, b = simulate(sc, "endurance"), simulate(sc, "srpt-ca")
    assert np.array_equal(a.completion_slot, b.completion_slot)
