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
import queue_tuning as tuning  # noqa: E402
import request_check  # noqa: E402
import request_plant  # noqa: E402
from queue_campaign import h9, h10  # noqa: E402

MASTER = "cd" * 32
STEPS = 12
PARAMS = tuning.configurations()[3]
HEAVY, LIGHT = "load 16", "load 1"
DESIGN = {"settings": {name: {"plant": "B", "mix": "own", "budget": "enforced", "load": load, "quality": 0.0, "width": 2,
                              "arms": {**{arm: PARAMS for arm in tuning.ARMS}, h10.STATIC: {}}}
                       for name, load in ((LIGHT, 1.0), (HEAVY, 16.0))}}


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
    assert len(jobs) == 2 * 5 * 3 and (pd.DataFrame(jobs).groupby("workload").seed.nunique() == 1).all()


@pytest.mark.parametrize("arm", ["joint", "joint_memory"])
def test_a_run_of_h10s_arms_is_the_check_s_with_the_queue_noted(short_runs, arm):
    ours, check = campaign.run(job(arm), DESIGN), request_check.run(job(arm), DESIGN)
    assert {k: ours[k] for k in check} == check
    assert 0.0 <= ours["waits"] <= 1.0 and ours["queue"] >= 0.0 and 0.0 <= ours["refused"] <= 1.0
    assert request_plant.RequestPlant.__name__ == "RequestPlant", "the plant that notes was left behind"


def test_the_new_arms_run_and_where_nothing_waits_they_do_what_wp9s_planner_does(short_runs):
    rows = {arm: campaign.run(job(arm, LIGHT), DESIGN) for arm in ("joint", "joint_unseen", "joint_once")}
    assert rows["joint"]["waits"] == 0.0 == rows["joint"]["queue"]
    assert len({row["J"] for row in rows.values()}) == 1


def test_what_waits_after_a_step_is_noted_for_every_tenant(short_runs):
    with campaign.noted() as kept, request_plant.installed(16.0):
        spec = h9.knobs.run_of(h9.condition_of(DESIGN, HEAVY), "pop002")
        result = h9.knobs.arms.execute("joint", PARAMS, spec, "enforced")
    waiting, came = zip(*kept)
    assert len(kept) == STEPS * result["tenants"] and min(waiting) >= 0.0 and sum(came) > 1000


def test_the_fixed_plan_has_a_j_and_a_run_that_raises_is_kept_with_its_error(short_runs):
    row = campaign.run(job(h10.STATIC), DESIGN)
    assert set(row) == {"setting", "arm", "workload", "seed", "J", "error"} and 0 < row["J"] < 5
    for arm in ("joint_once", h10.STATIC):
        failed = campaign.run_or_error(job(arm, workload="no such one"), DESIGN)
        assert math.isnan(failed["J"]) and failed["error"]


def test_a_folder_with_runs_is_refused_and_a_rehearsal_needs_a_folder(tmp_path):
    (tmp_path / h9.RUNS).write_bytes(b"")
    with pytest.raises(SystemExit, match="runs once"):
        campaign.execute(MASTER, DESIGN, 1, tmp_path, 1)
    for argv in (["--rehearsal"], ["--out", str(tmp_path)], ["--explored"], ["--part", "0/2"]):
        with pytest.raises(SystemExit):
            campaign.main(argv)
