"""November's calibration in the queue model's terms, and the target it carries to another speed."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import batch_fit  # noqa: E402
import november  # noqa: E402
import predict_old  # noqa: E402
import queue_fit as qf  # noqa: E402


def later(times: dict[str, float]) -> dict:
    """A calibration under which November's single requests take `times` as long."""
    tiers = {}
    for tier, k in times.items():
        rows = november.single_requests(tier)
        line, _ = qf.lone_line(rows)
        a, b, c = (float(x) * k for x in line)
        tiers[tier] = {"line": {"intercept_s": a, "per_prompt_token_s": b, "per_answer_token_s": c}}
    return {"tiers": tiers}


def test_the_committed_parameters_are_the_loops():
    assert json.loads((HERE / "november_parameters.json").read_text(encoding="utf-8")) == november.parameters()


def test_the_target_is_the_one_both_campaigns_were_predicted_and_scored_with():
    for name in ("predictions.json", "predictions_v2.json"):
        predictions = json.loads((HERE / name).read_text(encoding="utf-8"))["predictions"]
        assert {p["slo_ms"] for p in predictions} == {november.SLO_MS}


def test_the_parameters_give_back_the_measured_capacities():
    plant = qf.plant(november.parameters())
    for tier in qf.TIERS:
        t = plant.tiers[tier]
        assert t.speed(4) / t.l0_s == pytest.approx(november.curve(tier, 1)["mu_trace_rps"])
        assert sum(t.sizes) / len(t.sizes) == pytest.approx(1.0, abs=1e-5)
    assert -0.25 < plant.gamma < -0.2


def test_the_batch_law_gives_back_every_full_loop_within_its_noise():
    p = november.parameters()
    b = p["batches"]
    assert [x["point"] for x in b["loops"]] == ["small_r1", "small_r2", "small_r3", "mid_r1", "mid_r2"]
    assert all(x["speed"] == pytest.approx(x["fitted"], rel=0.03) for x in b["loops"]) and -0.3 < b["gamma"] < -0.2
    for tier, x in p["tiers"].items():
        rows, c = november.full_requests(tier, 1), x["batch"]
        prompt, answer = (sum(getattr(r, k) for r in rows) / len(rows) for k in ("prompt", "answer"))
        rate = 1 / batch_fit.mean_request_s(c, prompt, answer, 4)
        assert rate == pytest.approx(november.curve(tier, 1)["mu_trace_rps"], rel=0.03)
        assert c["steps_s"][0] == pytest.approx(x["line"]["per_answer_token_s"])
        assert np.diff(c["steps_s"], n=2) == pytest.approx([0, 0], abs=1e-9)         # no loop with two or three
        assert set(x["answers"]) <= set(range(1, 49)) and len(x["answers"]) > 60


def test_a_slower_host_gets_the_target_in_proportion():
    p = later({"small": 1.5, "mid": 2.0})
    assert november.slower(p) == pytest.approx({"small": 1.5, "mid": 2.0}, rel=1e-6)
    assert november.slo_ms(p) == pytest.approx(1.5 * november.SLO_MS, rel=1e-6)
    assert november.slo_ms(november.parameters()) == november.SLO_MS


def test_the_step_model_at_novembers_own_speed_is_the_one_wp11b_tested():
    then = json.loads((HERE / "predictions_v2.json").read_text(encoding="utf-8"))["calibration"]
    now = predict_old.levelled(later({"small": 1.0, "mid": 1.0}), november.CALIBRATION)
    for tier, old in then.items():
        for key in ("a", "b", "f0", "l0_s", "capacity_per_replica_rps", "replica_scaling_exponent"):
            assert now[tier][key] == pytest.approx(old[key], rel=1e-9), (tier, key)


def test_a_slower_host_keeps_the_shape_and_moves_the_level(tmp_path):
    for name, rate in {"small_r1": 0.2, "small_r2": 0.35, "mid_r1": 0.1, "mid_r2": 0.16}.items():
        (tmp_path / name).mkdir()
        (tmp_path / name / "load_curve_meta.json").write_text(json.dumps({"mu_trace_rps": rate}), encoding="utf-8")
    then = predict_old.levelled(later({"small": 1.0, "mid": 1.0}), november.CALIBRATION)
    now = predict_old.levelled(later({"small": 2.0, "mid": 3.0}), tmp_path)
    assert [now[t]["l0_s"] / then[t]["l0_s"] for t in ("small", "mid")] == pytest.approx([2.0, 3.0])
    assert [now[t]["capacity_per_replica_rps"] for t in ("small", "mid")] == [0.2, 0.1]
    assert all(now[t][k] == then[t][k] for t in now for k in ("a", "b", "f0"))
