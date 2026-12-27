"""The hosted campaign's plan and score: H8's frozen functions with a fourth arm, on records made up here."""

from __future__ import annotations

import json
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

LAPTOP = json.loads((campaign.REPO / "research" / "hvpa" / "predictions.json").read_text(encoding="utf-8"))
PREDICTIONS = {**LAPTOP, "regimes": [{**r, "gain_vs_A3": 0.25, "gain_vs_A1": 0.5, "gain_vs_A2": 0.4}
                                     for r in LAPTOP["regimes"]]}
DRAFT = {"draft": True, "alpha": 0.05, "equivalence_margin": 0.02,
         "H8_rank": {"predictor": "mean_index", "gain_of": "A3", "rank_correlation_min": 0.8}}


def write(runs: Path, regime: tuple[int, float], k: int, arm: str, cost: float, loss: float, index: float) -> None:
    path = pilot.record_path(runs, *regime, k, arm)
    path.parent.mkdir(parents=True, exist_ok=True)
    decisions = [{"loss": loss, "index": index}, {"loss": loss, "index": index}, {"loss": float("nan"), "index": index}]
    path.write_text(json.dumps({
        "arm": arm, "k6_job": "succeeded", "k6": {"requests": 1000, "attainment": 1.0}, "power": {},
        "watch": {"cost": cost, "max_gap_s": 10.0, "resizes": 2, "reversals": 1},
        **({"decisions": decisions} if arm in ("A3", "A4") else {})}), encoding="utf-8")


def make_runs(runs: Path, schedules: int, dearer: dict[str, float], seed: int = 0) -> None:
    """Joint control costs about 1; each other arm its surcharge more, the per-knob planner by its logged loss."""
    rng = np.random.default_rng(seed)
    for lr in LAPTOP["live_regimes"]:
        for k in range(schedules):
            loss, index = float(rng.uniform(0.5, 1.5)), float(rng.uniform(0.01, 0.03))
            for arm in four_arms.ARMS:
                extra = dearer.get(arm, 0.0) * (loss if arm == "A3" else 1.0) + float(rng.normal(0, 0.05))
                write(runs, (lr["width"], lr["sigma"]), k, arm, 1.0 + extra, loss, index)


@pytest.fixture
def pilot_runs(tmp_path) -> Path:
    make_runs(tmp_path / "pilot", pilot.PAIRS, {"A3": 0.3, "A1": 1.0, "A2": 0.8})
    return tmp_path / "pilot"


def test_the_plan_sizes_nine_contrasts_in_whole_blocks_and_runs_four_arms(pilot_runs):
    plan = campaign.make_plan(pilot_runs, PREDICTIONS, draw())
    assert len(plan["regimes"]) == 3 and plan["sizing"] == "after Holm"
    for r in plan["regimes"]:
        n = r["schedules_n"]
        assert set(r["contrasts"]) == {"A3", "A1", "A2"} and n % four_arms.BLOCK == 0 and n > 0
        assert all(c["power_after_holm"] >= 0.9 for c in r["contrasts"].values())
        assert [tuple(s["order"]) for s in r["schedules"]] == [four_arms.order(k) for k in range(n)]
        assert set(Counter(s["shape"] for s in r["schedules"]).values()) == {n // 6}
        assert len({s["seed"] for s in r["schedules"]}) == n
    assert pilot.ARMS == ("A4", "A3", "A1") and campaign.main_runs.BALANCE == 6


@pytest.fixture
def scored(pilot_runs, tmp_path) -> dict:
    plan = campaign.make_plan(pilot_runs, PREDICTIONS, draw())
    make_runs(tmp_path / "runs", max(r["schedules_n"] for r in plan["regimes"]), {"A3": 0.3, "A1": 1.0, "A2": -0.1}, 1)
    return {"plan": plan, "runs": tmp_path / "runs",
            "score": campaign.score(plan, tmp_path / "runs", DRAFT, PREDICTIONS)}


def test_the_score_supports_what_is_there_and_not_what_is_not(scored):
    by = {(c["width"], c["sigma"], c["arm"]): c for c in scored["score"]["contrasts"]}
    assert len(by) == 9
    assert all(c["supported"] == (arm != "A2") for (_, _, arm), c in by.items())
    account = scored["score"]["account"]
    assert account["rank"]["supported"] and account["better"]["supported"]
    assert account["rank"]["schedules"] == sum(r["schedules_n"] for r in scored["plan"]["regimes"])
    assert scored["score"]["decisions_without_loss"] == account["rank"]["schedules"]


def test_the_report_names_every_arm_and_a_draft(scored):
    text = campaign.report(scored["score"], {"draft": True, "plan_sha256": "p", "design_sha256": "d"})
    assert "DRAFT DESIGN" in text and "nan" not in text.split()
    assert all(f"| {name} |" in text for name in campaign.COMPARATORS.values())
    assert text.count("| joint |") == 3 and "over the 3 regimes" in text


def test_a_lost_run_leaves_its_contrast_only(scored):
    regime = scored["plan"]["regimes"][0]
    pilot.record_path(scored["runs"], regime["width"], regime["sigma"], 0, "A2").unlink()
    again = campaign.score(scored["plan"], scored["runs"], DRAFT, PREDICTIONS)
    left_out = {(c["width"], c["sigma"], c["arm"]): c["left_out"] for c in again["contrasts"]}
    assert left_out.pop((regime["width"], regime["sigma"], "A2")) == 1 and set(left_out.values()) == {0}


def test_plan_and_score_are_written_and_a_plan_only_once(pilot_runs, scored, tmp_path, monkeypatch):
    predictions, plan, design = tmp_path / "predictions.json", tmp_path / "plan.json", tmp_path / "design.json"
    predictions.write_text(json.dumps(PREDICTIONS), encoding="utf-8")
    design.write_text(json.dumps(DRAFT), encoding="utf-8")
    monkeypatch.setattr(campaign.small_draw, "load", lambda protocol, path: draw())
    args = ["plan", "--pilot", str(pilot_runs), "--predictions", str(predictions), "--out", str(plan)]
    assert campaign.main(args) == 0
    with pytest.raises(SystemExit, match="written once"):
        campaign.main(args)
    out = ["score", "--plan", str(plan), "--runs", str(scored["runs"]), "--predictions", str(predictions),
           "--design", str(design), "--out", str(tmp_path / "score")]
    with pytest.raises(SystemExit, match="draft"):
        campaign.main(out)
    assert campaign.main([*out, "--allow-draft"]) == 0
    assert json.loads((tmp_path / "score" / "score.json").read_text(encoding="utf-8"))["draft"] is True
