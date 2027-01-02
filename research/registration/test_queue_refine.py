"""H12's second tuning stage: the chosen planners once more, with headrooms far below the first range and far above."""

from __future__ import annotations

import dataclasses
import json
import math
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis"), str(HERE.parent / "plant2")]
import exploratory_knobs as knobs  # noqa: E402
import queue_refine as refine  # noqa: E402
import queue_tuning as tuning  # noqa: E402

FIRST_J = 1.0               # of every choice of the made-up first stage
HEAVY = tuning.name_of(max(tuning.LOADS))


@pytest.fixture
def chosen() -> dict:
    """A first stage that chose configuration 3 for everybody."""
    return {s: {a: {"config": 3, "tuning_J": FIRST_J, "params": dict(tuning.configurations()[3])} for a in tuning.ARMS}
            for s in tuning.SETTINGS}


@pytest.fixture
def few_jobs(monkeypatch) -> list[refine.Job]:
    jobs = [j for j in refine.jobs() if j.workload in tuning.workloads()[:3]]
    monkeypatch.setattr(refine, "jobs", lambda: jobs)
    return jobs


def table(jobs: list[refine.Job], best: float, at_best: float) -> pd.DataFrame:
    """Runs whose J is `at_best` at one headroom and grows with the distance from it."""
    return pd.DataFrame([{**j._asdict(), "J": at_best + abs(math.log(j.headroom / best)), "error": ""} for j in jobs])


def test_every_choice_is_tried_with_every_headroom_and_the_shards_split_the_runs():
    jobs = refine.jobs()
    assert len(jobs) == len(set(jobs)) == len(tuning.LOADS) * len(tuning.ARMS) * len(refine.GRID) * 60
    assert {j.workload for j in jobs} == set(tuning.workloads())
    shares = [tuning.share(jobs, i, 40) for i in range(40)]
    assert sorted(j for s in shares for j in s) == sorted(jobs)
    often = [max(Counter((j.setting, j.arm, j.headroom) for j in s).values()) for s in shares]
    assert set(often) == {2}, "every shard has every planner, none of them often"


def test_the_grid_goes_well_beyond_both_ends_of_the_range_that_was_drawn_from():
    drawn = tuning.queue_sight.HEADROOM
    assert list(refine.GRID) == sorted(set(refine.GRID)) and 1.0 in refine.GRID
    assert refine.GRID[0] < drawn.low / 2 and refine.GRID[-1] >= drawn.high * 2


def test_a_run_has_the_choice_with_the_headroom_asked_for(chosen, monkeypatch):
    whole = knobs.run_of
    monkeypatch.setattr(knobs, "run_of", lambda *a: dataclasses.replace(whole(*a), steps=25))
    own = chosen[HEAVY]["joint_ahead"]["params"]["headroom"]
    again = refine.run(refine.Job(HEAVY, "joint_ahead", own, "pop002"), chosen)
    assert again["error"] == "" and again["J"] == tuning.run(tuning.Job(HEAVY, "joint_ahead", 3, "pop002"))["J"]
    assert refine.run(refine.Job(HEAVY, "joint_ahead", 0.25, "pop002"), chosen)["J"] != again["J"]
    assert refine.run(refine.Job(HEAVY, "joint_ahead", 0.25, "no such one"), chosen)["error"]


def test_the_first_choice_stays_unless_another_headroom_did_better(few_jobs, chosen):
    better = refine.refined(table(few_jobs, best=0.5, at_best=0.9), chosen)[HEAVY]["joint_told"]
    assert better["params"] == {**chosen[HEAVY]["joint_told"]["params"], "headroom": 0.5}
    assert better["tuning_J"] == pytest.approx(0.9) and better["config"] == 3
    assert better["drawn"] == {"headroom": tuning.configurations()[3]["headroom"], "tuning_J": FIRST_J}
    worse = refine.refined(table(few_jobs, best=0.5, at_best=1.1), chosen)[HEAVY]["joint_told"]
    assert worse["params"] == chosen[HEAVY]["joint_told"]["params"] and worse["tuning_J"] == FIRST_J


def test_a_headroom_that_failed_once_is_out(few_jobs, chosen):
    rows = table(few_jobs, best=0.5, at_best=0.5)
    at = rows[(rows.setting == HEAVY) & (rows.arm == "joint_told") & (rows.headroom == 0.5)].index[0]
    rows.loc[at, "J"] = math.nan
    made = refine.refined(rows, chosen)[HEAVY]
    assert made["joint_told"]["params"]["headroom"] in (0.35, 0.7) and made["joint_sees"]["params"]["headroom"] == 0.5


def test_shards_that_lack_a_run_are_refused_and_all_of_them_make_the_choice(few_jobs, chosen, tmp_path, monkeypatch):
    (tmp_path / tuning.CHOICES).write_text(json.dumps(chosen), encoding="utf-8")
    monkeypatch.setattr(refine, "FIRST", tmp_path / tuning.CHOICES)
    rows = table(few_jobs, best=2.0, at_best=0.5)
    for i in range(3):
        (tmp_path / "shards" / str(i)).mkdir(parents=True)
        knobs.write_csv(rows[i::3], tmp_path / "shards" / str(i) / "rows.csv.gz")
    made = refine.select(tmp_path / "shards", tmp_path / "out")
    assert {pick["params"]["headroom"] for of in made.values() for pick in of.values()} == {2.0}
    assert json.loads((tmp_path / "out" / refine.REFINED).read_text(encoding="utf-8")) == made
    assert (tmp_path / "out" / refine.REFINING).exists()
    knobs.write_csv(rows[2::3].iloc[1:], tmp_path / "shards" / "2" / "rows.csv.gz")
    with pytest.raises(SystemExit, match="exactly once"):
        refine.select(tmp_path / "shards", tmp_path / "other")
