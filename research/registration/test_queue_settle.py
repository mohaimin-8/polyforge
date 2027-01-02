"""H12's fourth tuning round: the chosen planners once more, with headrooms on both sides of their own."""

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
import queue_settle as settle  # noqa: E402
import queue_tuning as tuning  # noqa: E402

STANDING_J, OWN = 1.0, 0.8
HEAVY = tuning.name_of(max(tuning.LOADS))


@pytest.fixture
def standing() -> dict:
    """A third round that left every planner with the same configuration."""
    params = {**tuning.configurations()[3], "headroom": OWN}
    return {s: {a: {"tuning_J": STANDING_J, "params": params, "draw": 5} for a in tuning.ARMS}
            for s in tuning.SETTINGS}


@pytest.fixture
def few_jobs(monkeypatch, standing) -> list[settle.Job]:
    monkeypatch.setattr(tuning, "workloads", lambda: ["pop002", "pop005", "pop011"])
    return settle.jobs(standing)


def table(jobs: list[settle.Job], best: float, at_best: float) -> pd.DataFrame:
    """Runs whose J is `at_best` at one headroom and grows with the distance from it."""
    return pd.DataFrame([{**j._asdict(), "J": at_best + abs(math.log(j.headroom / best)), "error": ""} for j in jobs])


def test_every_choice_is_tried_with_twelve_headrooms_around_its_own_and_the_shards_split_the_runs(standing):
    standing[HEAVY]["joint_told"] = {**standing[HEAVY]["joint_told"],
                                     "params": {**standing[HEAVY]["joint_told"]["params"], "headroom": 0.5}}
    jobs = settle.jobs(standing)
    assert len(jobs) == len(set(jobs)) == len(tuning.LOADS) * len(tuning.ARMS) * 12 * 60
    tried = sorted({j.headroom for j in jobs if (j.setting, j.arm) == (HEAVY, "joint_told")})
    assert tried[0] == 0.25 and tried[-1] == 1.0 and 0.5 not in tried
    steps = [math.log(b / a) for a, b in zip(tried, tried[1:])]
    assert steps == pytest.approx([steps[0]] * 5 + [2 * steps[0]] + [steps[0]] * 5, rel=1e-4), "even, its own left out"
    shares = [tuning.share(jobs, i, 40) for i in range(40)]
    assert sorted(j for s in shares for j in s) == sorted(jobs)
    assert {max(Counter((j.setting, j.arm, j.headroom) for j in s).values()) for s in shares} == {2}


def test_a_run_has_the_standing_configuration_with_the_headroom_asked_for(standing, monkeypatch):
    whole = knobs.run_of
    monkeypatch.setattr(knobs, "run_of", lambda *a: dataclasses.replace(whole(*a), steps=25))
    job = next(j for j in settle.jobs(standing) if (j.setting, j.arm) == (HEAVY, "joint_ahead"))
    params = {**standing[HEAVY]["joint_ahead"]["params"], "headroom": job.headroom}
    assert settle.run(job, standing)["J"] == tuning.scored(HEAVY, "joint_ahead", params, job.workload)["J"]


def test_a_round_begins_from_what_the_one_before_it_chose(tmp_path, monkeypatch):
    for name, value in (("chosen.json", 3), ("settled-4.json", 4), ("settled-5.json", 5)):
        (tmp_path / name).write_text(json.dumps(value), encoding="utf-8")
    monkeypatch.setattr(settle, "QUEUE", tmp_path)
    assert [settle.what_stands(number) for number in (4, 5, 6)] == [3, 4, 5]


def test_what_stands_is_kept_unless_another_headroom_did_better(few_jobs, standing):
    nearest = min({j.headroom for j in few_jobs}, key=lambda h: abs(h - 0.6))
    better = settle.settled(table(few_jobs, best=nearest, at_best=0.9), standing)[HEAVY]["joint_told"]
    assert better == {"tuning_J": pytest.approx(0.9), "params": {**standing[HEAVY]["joint_told"]["params"],
                                                                 "headroom": nearest},
                      "before": {"headroom": OWN, "tuning_J": STANDING_J}}
    worse = settle.settled(table(few_jobs, best=nearest, at_best=1.1), standing)[HEAVY]["joint_told"]
    assert worse["params"] == standing[HEAVY]["joint_told"]["params"] and worse["tuning_J"] == STANDING_J


def test_a_headroom_that_failed_once_is_out(few_jobs, standing):
    nearest = min({j.headroom for j in few_jobs}, key=lambda h: abs(h - 0.6))
    rows = table(few_jobs, best=nearest, at_best=0.5)
    at = rows[(rows.setting == HEAVY) & (rows.arm == "joint_told") & (rows.headroom == nearest)].index[0]
    rows.loc[at, "J"] = math.nan
    made = settle.settled(rows, standing)[HEAVY]
    assert made["joint_told"]["params"]["headroom"] != nearest == made["joint_sees"]["params"]["headroom"]


def test_the_largest_fall_is_that_of_the_planner_that_gained_most(few_jobs, standing):
    rows = table(few_jobs, best=0.6, at_best=2.0)
    assert settle.largest_fall(settle.settled(rows, standing)) == 0.0
    hit = (rows.setting == HEAVY) & (rows.arm == "joint_told") & (rows.headroom == rows.headroom.min())
    rows.loc[hit, "J"] = 0.97
    assert settle.largest_fall(settle.settled(rows, standing)) == pytest.approx(0.03)


def test_shards_that_lack_a_run_are_refused_and_all_of_them_make_the_choice(few_jobs, standing, tmp_path, monkeypatch):
    (tmp_path / settle.choices_of(4)).write_text(json.dumps(standing), encoding="utf-8")
    monkeypatch.setattr(settle, "QUEUE", tmp_path)
    rows = table(few_jobs, best=1.6, at_best=0.5)
    for i in range(3):
        (tmp_path / "shards" / str(i)).mkdir(parents=True)
        knobs.write_csv(rows[i::3], tmp_path / "shards" / str(i) / "rows.csv.gz")
    made = settle.select(tmp_path / "shards", tmp_path / "out", 5)
    assert {pick["params"]["headroom"] for of in made.values() for pick in of.values()} == {1.6}
    assert json.loads((tmp_path / "out" / "settled-5.json").read_text(encoding="utf-8")) == made
    assert (tmp_path / "out" / "settling-5.csv.gz").exists()
    knobs.write_csv(rows[2::3].iloc[1:], tmp_path / "shards" / "2" / "rows.csv.gz")
    with pytest.raises(SystemExit, match="exactly once"):
        settle.select(tmp_path / "shards", tmp_path / "other", 5)
