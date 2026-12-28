import pytest

from uavsched.cli import main


def test_run_sweep_and_plot(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("service_time_s: 1\ntraffic: {users: 4}\n")
    sweeps = tmp_path / "s.yaml"
    sweeps.write_text("load: {parameter: traffic.load, values: [0.5, 1.5], label: Load}\n")
    out, figs = tmp_path / "r", tmp_path / "f"
    common = ["--config", str(cfg), "--seeds", "2", "--workers", "1", "--out", str(out)]
    main(["run", *common])
    main(["sweep", *common, "--sweeps", str(sweeps)])
    main(["plot", "--out", str(out), "--figures", str(figs)])
    assert (figs / "load.png").stat().st_size > 10_000
    assert (figs / "load.csv").exists()
    with pytest.raises(SystemExit):
        main(["sweep", *common, "--sweeps", str(sweeps), "--only", "nope"])
