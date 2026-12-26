"""H10's scorer: H9's tests on the runs with memory, the best fixed plan beside them, and the power of the tests."""

from __future__ import annotations

import dataclasses
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis"), str(HERE.parent / "plant2")]
import exploratory_knobs as knobs  # noqa: E402
import memory_campaign as campaign  # noqa: E402
import memory_score as scorer  # noqa: E402
import memory_tuning as tuning  # noqa: E402

ARMS = {**{arm: tuning.configurations(arm)[3] for arm in knobs.arms.TUNED}, campaign.STATIC: {}}
DESIGN = {
    "workloads": 300, "alpha": 0.05,
    "settings": {name: {"plant": "B", "mix": "own", "budget": "enforced", "load": load, "quality": 0.0, "width": 2,
                        "arms": ARMS} for name, load in (("B own", 1.0), ("B load", 16.0))},
    "tests": {
        "more": {"measure": "J", "claim": "2% worse", "contrasts": [{"B load": {"per_knob": 1, "joint": -1.02}}]},
        "fixed": {"measure": "J", "claim": "worse than the best fixed plan", "contrasts": [
            {"B own": {"joint": 1, "static": -1}}, {"B own": {"rules": 1, "static": -1}}]}}}
NAMES = ["pop002", "pop005", "pop011"]


@pytest.fixture(scope="module")
def runs() -> pd.DataFrame:
    """Every arm of both settings on three workloads, in runs of 25 steps."""
    with pytest.MonkeyPatch.context() as patch:
        whole = knobs.run_of
        patch.setattr(knobs, "run_of", lambda *a: dataclasses.replace(whole(*a), steps=25))
        patch.setattr(knobs.protocol, "pick_workloads", lambda split, n=None: NAMES)
        rows = pd.DataFrame([campaign.run_or_error(job, DESIGN) for job in campaign.explored_jobs(DESIGN)])
    assert (rows.error == "").all()
    return rows


def test_the_exploration_has_every_arm_on_wp9s_held_out_workloads_with_their_own_demand():
    jobs = pd.DataFrame(campaign.explored_jobs(DESIGN))
    held_out = knobs.protocol.pick_workloads("evaluation")
    assert len(jobs) == 2 * 6 * len(held_out) and not jobs.duplicated().any()
    assert set(jobs.workload) == set(held_out) and set(held_out).isdisjoint(knobs.protocol.pick_workloads("tuning"))
    own = {w: knobs.run_of(knobs.CONDITIONS["B own"], w).seed for w in held_out[:3]}
    assert all(set(jobs[jobs.workload == w].seed) == {seed} for w, seed in own.items())


def test_the_power_is_the_share_of_samples_that_the_test_rejects():
    seen = np.random.default_rng(0).normal(0.2, 1.0, 400)
    mean, sd, rng = seen.mean(), seen.std(ddof=1), np.random.default_rng(1)
    samples = rng.normal(mean, sd, (4000, 150))
    rejected = stats.ttest_1samp(samples, 0.0, axis=1, alternative="greater").pvalue < 0.01
    assert scorer.power(seen, 150, 0.01) == pytest.approx(rejected.mean(), abs=0.03)
    assert scorer.power(seen, 600, 0.01) > scorer.power(seen, 150, 0.01)


def test_a_claim_with_several_sums_has_the_power_of_the_smallest(runs):
    both = DESIGN["tests"]["fixed"]
    alone = [scorer.weakest_power({**both, "contrasts": [c]}, runs, 300, 0.01) for c in both["contrasts"]]
    assert scorer.weakest_power(both, runs, 300, 0.01) == min(alone)


def test_every_controller_is_set_against_the_best_fixed_plan(runs):
    by = scorer.against_fixed(runs).set_index(["setting", "arm"])
    assert len(by) == 2 * 5 and campaign.STATIC not in by.index.get_level_values("arm")
    j = runs.pivot(index=["setting", "workload"], columns="arm", values="J")
    apart = (j["layers"] - j["static"]).loc["B load"]
    row = by.loc[("B load", "layers")]
    assert row.apart == pytest.approx(apart.mean()) and row.worse == (apart > 0).sum() and row.workloads == 3
    assert row.low <= row.apart <= row.high and row.percent == pytest.approx(100 * row.apart / row.fixed)


def test_the_reports_hold_the_tests_and_name_every_arm(runs):
    draw = {"round": 35_000_000, "round_due_utc": "u", "t0": "t", "commit": "0123456789"}
    before, after = scorer.explored(runs, DESIGN), scorer.report(runs, DESIGN, draw)
    for text in (before, after):
        assert "| **more** | `B load` | 2% worse | J(per-knob) − 1.02 J(joint) |" in text
        assert "J(joint) − J(best fixed plan)" in text or "J(rules) − J(best fixed plan)" in text
        assert "| B own | independent layers | " in text and "36 runs, 0 failed" in text
        assert "nan" not in text.lower().split("## readings")[1]
    assert "at Holm's strictest threshold (0.0250)" in before and "drand round 35,000,000" in after


def test_runs_that_are_not_the_designs_are_refused(tmp_path, monkeypatch, runs):
    monkeypatch.setattr(campaign, "load_design", lambda: DESIGN)
    knobs.write_csv(runs, tmp_path / campaign.h9.RUNS)
    with pytest.raises(SystemExit, match="not the ones"):
        scorer.main(["--explored", str(tmp_path)])
    monkeypatch.setattr(knobs.protocol, "pick_workloads", lambda split, n=None: NAMES)
    assert scorer.main(["--explored", str(tmp_path)]) == 0
    assert (tmp_path / scorer.EXPLORED).read_text(encoding="utf-8").startswith("# H10 before its protocol")


def test_a_failed_run_takes_its_workload_out_of_the_tests_that_need_it(runs):
    broken = runs.copy()
    hit = (broken.arm == "rules") & (broken.setting == "B own") & (broken.workload == NAMES[0])
    broken.loc[hit, ["J", "error"]] = [math.nan, "ValueError: x"]
    scored = scorer.h9.score(broken, DESIGN)
    assert scored["fixed"]["left_out"] == 1 and scored["more"]["left_out"] == 0
