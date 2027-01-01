"""H12's campaign: H10's rows on the plant that follows every request, for planners that treat the queue differently."""

from __future__ import annotations

import dataclasses
import math
import sys
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis"), str(HERE.parent / "plant2")]
import queue_campaign as campaign  # noqa: E402
import queue_sight  # noqa: E402
import queue_tuning as tuning  # noqa: E402
import request_check  # noqa: E402
import request_fixed  # noqa: E402
import request_plant  # noqa: E402
from queue_campaign import h9, h10  # noqa: E402

MASTER = "cd" * 32
STEPS = 12
PARAMS = tuning.configurations()[3]
HEAVY, LIGHT = "load 16", "load 1"
ALL = {**{arm: PARAMS for arm in tuning.ARMS}, h10.STATIC: {}}
DESIGN = {"settings": {name: {"plant": "B", "mix": "own", "budget": "enforced", "load": load, "quality": 0.0,
                              "width": 2, "arms": ALL} for name, load in ((LIGHT, 1.0), (HEAVY, 16.0))}}


@pytest.fixture
def short_runs(monkeypatch):
    whole = h9.knobs.run_of
    monkeypatch.setattr(h9.knobs, "run_of", lambda *a: dataclasses.replace(whole(*a), steps=STEPS))


def job(arm: str, setting: str = HEAVY, workload: str = "pop002") -> dict:
    return {"setting": setting, "arm": arm, "workload": workload, "seed": 7}


def test_the_workloads_are_new_and_follow_from_the_master():
    drawn = campaign.draw_workloads(MASTER, 3)
    assert [w["workload"] for w in drawn] == ["pop4000", "pop4001", "pop4002"]
    assert [w["tenants"] for w in drawn] == [w["tenants"] for w in h9.draw_workloads(MASTER, 3)]


def test_every_arm_meets_the_same_demand_of_a_workload_at_every_load():
    jobs = h9.jobs(MASTER, DESIGN, campaign.draw_workloads(MASTER, 3))
    assert len(jobs) == 2 * 6 * 3 and (pd.DataFrame(jobs).groupby("workload").seed.nunique() == 1).all()


@pytest.mark.parametrize("arm, h10s", [("joint_told", "joint"), ("joint_sees", "joint_memory")])
def test_without_a_headroom_two_arms_are_those_of_h10s_check_with_the_queue_noted(short_runs, arm, h10s):
    plain = {k: v for k, v in PARAMS.items() if k != "headroom"}
    heavy = {**DESIGN["settings"][HEAVY], "arms": {arm: {**plain, "headroom": 1.0}, h10s: plain}}
    design = {"settings": {HEAVY: heavy}}
    ours, check = campaign.run(job(arm), design), request_check.run(job(h10s), design)
    assert {k: ours[k] for k in check if k != "arm"} == {k: v for k, v in check.items() if k != "arm"}
    assert all(0.0 <= ours[k] <= 1.0 for k in ("waits", "refused", "several")) and ours["queue"] >= 0.0
    assert ours["turned"] > 0.0 if arm == "joint_sees" else math.isnan(ours["turned"])
    assert request_plant.RequestPlant.__name__ == "RequestPlant", "the plant that notes was left behind"


def test_every_arm_runs_and_where_nothing_waits_it_is_the_same_to_be_told(short_runs):
    rows = {arm: campaign.run(job(arm, LIGHT), DESIGN) for arm in tuning.ARMS}
    assert {(row["waits"], row["queue"], row["error"]) for row in rows.values()} == {(0.0, 0.0, "")}
    assert rows["joint_told"]["J"] == rows["joint_unseen"]["J"] and rows["joint_sees"]["J"] == rows["joint_ahead"]["J"]
    assert rows["joint_sees"]["turned"] == rows["joint_ahead"]["turned"] == 0.0


def test_a_shadow_plans_as_the_other_planner_would_and_leaves_no_trace(short_runs):
    """Until the first plan that the sight turns, the two runs are the same; so their first turned plans are, too."""
    seen, params, own = {}, {**PARAMS, "headroom": 1.0}, job("joint_sees")
    spec = dataclasses.replace(h9.knobs.run_of(h9.condition_of(DESIGN, HEAVY), own["workload"]), seed=own["seed"])
    queue_sight.register()
    for arm in ("joint_sees", "joint_ahead"):
        with campaign.shadowed() as turned, request_plant.installed(16.0):
            watched = h9.knobs.arms.execute(arm, params, spec, "enforced")["metrics"]
        with request_plant.installed(16.0):
            assert h9.knobs.arms.execute(arm, params, spec, "enforced")["metrics"] == watched
        seen[arm] = turned
    first = {arm: turned.index(True) for arm, turned in seen.items()}
    assert first["joint_sees"] == first["joint_ahead"] > 0
    assert "plan" not in vars(queue_sight.LawPlanner)


def test_what_waits_after_a_step_is_noted_for_every_tenant(short_runs):
    with campaign.noted() as kept, request_plant.installed(16.0):
        spec = h9.knobs.run_of(h9.condition_of(DESIGN, HEAVY), "pop002")
        result = h9.knobs.arms.execute("joint_told", PARAMS, spec, "enforced")
    waiting, came = zip(*kept)
    assert len(kept) == STEPS * result["tenants"] and min(waiting) >= 0.0 and sum(came) > 1000


def test_the_fixed_plan_has_a_j_and_a_run_that_raises_is_kept_with_its_error(short_runs):
    row = campaign.run(job(h10.STATIC), DESIGN)
    assert set(row) == {"setting", "arm", "workload", "seed", "J", "error"} and 0 < row["J"] < 5
    for arm in ("joint_fresh", h10.STATIC):
        failed = campaign.run_or_error(job(arm, workload="no such one"), DESIGN)
        assert math.isnan(failed["J"]) and failed["error"]


@pytest.mark.parametrize("load", tuning.LOADS[1:-1])
def test_the_best_fixed_plan_does_not_hang_on_the_rule_for_smaller_caches_at_the_loads_that_h10_had_not(
        short_runs, monkeypatch, load):
    spec = h9.knobs.run_of(tuning.SETTINGS[tuning.name_of(load)], "pop002")
    by_the_rule = request_fixed.best_fixed(spec, load)
    monkeypatch.setattr(request_fixed, "SLACK", math.inf)
    assert request_fixed.best_fixed(spec, load) == by_the_rule


def test_a_folder_with_runs_is_refused_and_a_rehearsal_needs_a_folder(tmp_path):
    (tmp_path / h9.RUNS).write_bytes(b"")
    with pytest.raises(SystemExit, match="runs once"):
        campaign.execute(MASTER, DESIGN, 1, tmp_path, 1)
    for argv in (["--rehearsal"], ["--out", str(tmp_path)], ["--explored"], ["--part", "0/2"]):
        with pytest.raises(SystemExit):
            campaign.main(argv)
