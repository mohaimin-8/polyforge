"""WP17 main runs: a host slower than the calibrated one gets no reference, and no run."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import host_speed as hs  # noqa: E402


def test_the_target_is_the_calibrations_rate_of_one_core():
    calibration = json.loads(hs.CALIBRATION.read_text(encoding="utf-8"))
    curve = json.loads((hs.CALIBRATION.parent / "calibration_curves" / "c1000m" / "load_curve_meta.json")
                       .read_text(encoding="utf-8"))
    assert hs.calibrated_rps(calibration) == pytest.approx((curve["mu_pre_rps"] + curve["mu_post_rps"]) / 2)


def test_the_probe_is_the_calibrations_closed_loop_on_one_pod_of_one_core():
    job = hs.probe_job()
    command = job["spec"]["template"]["spec"]["containers"][0]["command"]
    assert command[command.index("--cpu") + 1] == "1" and "--replicas" not in command
    assert command[-2:] == ["--phases", "capacity"]
    assert job["metadata"]["name"] == hs.JOB and not hs.JOB.startswith("wp17-load-")   # the guard deletes those


def test_a_slow_host_gets_no_reference(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(hs, "REFERENCE", tmp_path / "host_speed.json")
    monkeypatch.setattr(hs, "service_rps", lambda: 11.4)
    assert hs.main([]) == 1
    assert not hs.REFERENCE.exists() and "63 %" in capsys.readouterr().out


def test_a_host_at_the_calibrated_speed_becomes_the_reference(tmp_path, monkeypatch):
    monkeypatch.setattr(hs, "REFERENCE", tmp_path / "out" / "host_speed.json")
    monkeypatch.setattr(hs, "service_rps", lambda: 17.0)
    monkeypatch.setattr(hs, "hash_rate", lambda: 1500.0)
    assert hs.main([]) == 0
    got = json.loads(hs.REFERENCE.read_text(encoding="utf-8"))
    assert got["hash_mb_s"] == 1500.0 and got["service_rps"] == 17.0


def test_an_old_reference_does_not_outlive_a_check_that_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(hs, "REFERENCE", tmp_path / "host_speed.json")
    hs.REFERENCE.write_text(json.dumps({"hash_mb_s": 1500.0}), encoding="utf-8")
    monkeypatch.setattr(hs, "service_rps", lambda: 11.4)
    assert hs.main([]) == 1 and not hs.REFERENCE.exists()


def test_a_host_is_slower_only_below_the_tolerance(tmp_path, monkeypatch):
    monkeypatch.setattr(hs, "REFERENCE", tmp_path / "host_speed.json")
    hs.REFERENCE.write_text(json.dumps({"hash_mb_s": 1000.0}), encoding="utf-8")
    assert hs.slower(lambda: 1000.0 * (1 - hs.HOST_TOLERANCE)) == ""
    assert hs.slower(lambda: 1300.0) == ""
    assert "60 %" in hs.slower(lambda: 600.0)


def test_the_best_burst_counts_since_other_programs_can_only_slow_one_down():
    bursts = iter([500.0, 1490.0, 1500.0, 900.0])
    assert hs.hash_rate(bursts=4, burst=lambda: next(bursts)) == 1500.0
    assert hs.hash_rate(bursts=2) > 0
