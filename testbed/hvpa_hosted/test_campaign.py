"""The hosted campaign's plan and score, on records made up here."""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "hvpa"), str(HERE.parents[1] / "research" / "registration")]

import campaign  # noqa: E402
import four_arms  # noqa: E402
import pilot  # noqa: E402
from test_main_runs import draw  # noqa: E402

PREDICTIONS = campaign.read(campaign.PREDICTIONS)
REGIMES = [campaign.regime_name(r) for r in PREDICTIONS["regimes"]]
DESIGN = {"draft": True, "alpha": 0.05, "schedules": 24, "tests": {
    "a": {"claim": "joint control costs less than the per-knob planner", "regimes": REGIMES,
          "sums": [{"A3": 1, "A4": -1.02}]},
    "b": {"claim": "in one regime it costs less than either autoscaler pair", "regimes": REGIMES[:1],
          "sums": [{"A1": 1, "A4": -1}, {"A2": 1, "A4": -1}]}}}
SCHEDULES = 6


def write(runs: Path, regime: dict, k: int, arm: str, cost: float, loss: float, index: float) -> None:
    path = pilot.record_path(runs, regime["width"], regime["sigma"], k, arm)
    path.parent.mkdir(parents=True, exist_ok=True)
    decisions = [{"loss": loss, "index": index}, {"loss": loss, "index": index}, {"loss": float("nan"), "index": index}]
    path.write_text(json.dumps({
        "arm": arm, "k6_job": "succeeded", "k6": {"requests": 1000, "attainment": 1.0}, "power": {},
        "watch": {"cost": cost, "max_gap_s": 10.0, "resizes": 2, "reversals": 1},
        **({"decisions": decisions} if arm in ("A3", "A4") else {})}), encoding="utf-8")


@pytest.fixture(scope="module")
def plan() -> dict:
    return campaign.make_plan(DESIGN, PREDICTIONS, draw())


@pytest.fixture
def made(plan, tmp_path) -> dict:
    """Joint control costs about 1. The per-knob planner costs more, by the regime's place in the twin's ranking and
    by the loss it logs; the pair on CPU costs 1 more, the pair on the rate 0.1 less."""
    short = {**plan, "regimes": [{**r, "schedules": r["schedules"][:SCHEDULES]} for r in plan["regimes"]]}
    rng, runs = np.random.default_rng(1), tmp_path / "runs"
    ranks = np.argsort(np.argsort([r["gain_vs_A3"] for r in PREDICTIONS["regimes"]]))
    for r, rank in zip(short["regimes"], ranks):
        for sc in r["schedules"]:
            loss, index = float(rng.uniform(0.0, 0.3)), float(rng.uniform(0.01, 0.03))
            for arm, dearer in (("A4", 0.0), ("A3", 0.1 + rank + loss), ("A1", 1.0), ("A2", -0.1)):
                write(runs, r, sc["k"], arm, 1.0 + dearer + float(rng.normal(0, 0.01)), loss, index)
    return {"plan": short, "runs": runs, "score": campaign.score(short, runs, DESIGN, PREDICTIONS)}


def test_every_regime_meets_every_pair_of_a_shape_and_an_order_once(plan):
    assert [campaign.regime_name(r) for r in plan["regimes"]] == REGIMES and len(REGIMES) == 9
    for r in plan["regimes"]:
        pairs = Counter((s["shape"], tuple(s["order"])) for s in r["schedules"])
        assert len(pairs) == 24 and set(pairs.values()) == {1}
        assert set(r["targets"]) == set(four_arms.ARMS)
    seeds = [s["seed"] for r in plan["regimes"] for s in r["schedules"]]
    assert len(set(seeds)) == len(seeds) == 216


def test_the_schedules_with_one_k_hold_every_shape(plan):
    for k in range(24):
        assert len({r["schedules"][k]["shape"] for r in plan["regimes"]}) == 6


def test_a_plan_out_of_balance_is_refused():
    with pytest.raises(SystemExit, match="equally often"):
        campaign.make_plan({**DESIGN, "schedules": 12}, PREDICTIONS, draw())


def test_the_claims_stand_on_their_weakest_sum(made):
    claims = made["score"]["claims"]
    assert claims["a"]["supported"] and claims["a"]["n"] == SCHEDULES and claims["a"]["left_out"] == 0
    assert not claims["b"]["supported"] and claims["b"]["contrast"] == {REGIMES[0]: {"A2": 1, "A4": -1}}


def test_a_sum_runs_over_the_regimes_of_its_claim(made):
    expected = sum(0.1 + rank + 0.15 - 0.02 for rank in range(9))
    assert made["score"]["claims"]["a"]["mean"] == pytest.approx(expected, abs=0.5)


def test_the_account_and_the_twins_ranking_are_one_family(made):
    tests = made["score"]["account"]["tests"]
    assert set(tests) == {"rank", "better", "twin"} and all(t["supported"] for t in tests.values())
    assert tests["twin"]["value"] == pytest.approx(1.0) and tests["twin"]["p"] == pytest.approx(1 / math.factorial(9))
    assert tests["twin"]["p_holm"] == pytest.approx(3 * tests["twin"]["p"])
    assert made["score"]["account"]["without_loss"] == 9 * SCHEDULES


def test_gains_that_never_vary_rank_nothing(made):
    table = campaign.runs_table(made["plan"], made["runs"])
    flat = table.assign(J=table.arm.map({"A4": 1.0, "A3": 2.0, "A1": 1.0, "A2": 1.0}))
    assert campaign.twin_test(flat, PREDICTIONS)["p"] == 1.0


def test_a_lost_run_leaves_its_schedule_out_of_the_claims_that_need_it(made):
    r = made["plan"]["regimes"][1]
    pilot.record_path(made["runs"], r["width"], r["sigma"], r["schedules"][0]["k"], "A3").unlink()
    again = campaign.score(made["plan"], made["runs"], DESIGN, PREDICTIONS)
    assert (again["claims"]["a"]["left_out"], again["claims"]["b"]["left_out"]) == (1, 0)
    assert again["runs"] == again["planned"] - 1 == 4 * 9 * SCHEDULES - 1


def test_the_report_has_every_arm_and_regime_and_names_a_draft(made):
    text = campaign.report(made["score"], {"draft": True, "plan_sha256": "p", "design_sha256": "d"}, PREDICTIONS)
    assert "DRAFT DESIGN" in text and "nan" not in text.lower()
    assert all(text.count(f"| {name} | {SCHEDULES} |") == 9 for name in campaign.NAMES.values())
    assert "J(per-knob) − 1.02 J(joint)" in text and "| all | J(per-knob)" in text


def test_other_predictions_than_the_plans_are_refused(made):
    with pytest.raises(SystemExit, match="other twin predictions"):
        campaign.score(made["plan"], made["runs"], DESIGN, {**PREDICTIONS, "draws": 0})


def test_plan_and_score_are_written_and_a_plan_only_once(made, tmp_path, monkeypatch):
    plan, design = tmp_path / "plan.json", tmp_path / "design.json"
    design.write_text(json.dumps({**DESIGN, "draft": False}), encoding="utf-8")
    monkeypatch.setattr(campaign.small_draw, "load", lambda protocol, path: draw())
    args = ["plan", "--design", str(design), "--out", str(plan)]
    assert campaign.main(args) == 0
    with pytest.raises(SystemExit, match="written once"):
        campaign.main(args)
    design.write_text(json.dumps(DESIGN), encoding="utf-8")
    plan.write_text(json.dumps(made["plan"]), encoding="utf-8")
    out = ["score", "--plan", str(plan), "--runs", str(made["runs"]), "--design", str(design), "--out",
           str(tmp_path / "score")]
    with pytest.raises(SystemExit, match="draft"):
        campaign.main(out)
    assert campaign.main([*out, "--allow-draft"]) == 0
    assert json.loads((tmp_path / "score" / "score.json").read_text(encoding="utf-8"))["draft"] is True
