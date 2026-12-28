import json

import pandas as pd
import pytest

from uavsched.config import SimConfig, load_config
from uavsched.experiments import METHODS, load_sweep, paired_difference, run_grid, save_run

TINY = SimConfig.model_validate({"service_time_s": 1.0, "traffic": {"users": 4}})


def test_grid_has_one_row_per_method_seed_and_value():
    df = run_grid(TINY, seeds=range(2), parameter="traffic.load", values=[0.5, 1.5], workers=1)
    assert len(df) == 2 * 2 * len(METHODS)
    assert set(df["method"]) == set(METHODS)
    assert set(df["value"]) == {0.5, 1.5}
    assert (df["completed"] <= df["bound_completed"] + 1e-9).all()


def test_unknown_parameter_rejected():
    with pytest.raises(KeyError):
        run_grid(TINY, seeds=[0], parameter="traffic.nope", values=[1], workers=1)


def test_paired_difference_uses_matching_seeds():
    df = pd.DataFrame(
        {
            "method": ["a", "a", "b", "b"],
            "seed": [0, 1, 1, 0],
            "value": [0, 0, 0, 0],
            "completed": [5.0, 9.0, 8.0, 4.0],
        }
    )
    row = paired_difference(df, "completed", "a", "b").iloc[0]
    assert row["mean"] == 1 and row["ci95"] == 0


def test_saved_run_can_be_rebuilt(tmp_path):
    df = run_grid(TINY, seeds=[0], workers=1)
    save_run(tmp_path / "x", df, TINY, "abc", {"seeds": [0]})
    meta = json.loads((tmp_path / "x" / "meta.json").read_text())
    assert SimConfig.model_validate(meta["config"]) == TINY
    assert {"commit", "version", "seeds"} <= meta.keys()
    assert len(pd.read_csv(tmp_path / "x" / "runs.csv")) == len(METHODS)


def test_shipped_configs_are_valid():
    load_config("configs/default.yaml")
    sweeps = load_sweep("configs/sweeps.yaml")
    assert sweeps
    for spec in sweeps.values():
        for v in spec.values:
            spec.apply(SimConfig()).with_value(spec.parameter, v)
