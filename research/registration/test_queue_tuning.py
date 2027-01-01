"""H12's tuning: H10's rule for five planners at every load, on the plant that follows every request."""

from __future__ import annotations

import dataclasses
import math
import sys
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis"), str(HERE.parent / "plant2")]
import exploratory_knobs as knobs  # noqa: E402
import memory_tuning as h10  # noqa: E402
import queue_tuning as tuning  # noqa: E402

FEW = 3             # workloads and configurations of the made-up tables


@pytest.fixture
def short_runs(monkeypatch):
    whole = knobs.run_of
    monkeypatch.setattr(knobs, "run_of", lambda *a: dataclasses.replace(whole(*a), steps=25))


@pytest.fixture
def few_jobs(monkeypatch):
    jobs = [j for j in tuning.jobs() if j.config < FEW and j.workload in tuning.workloads()[:FEW]]
    monkeypatch.setattr(tuning, "jobs", lambda: jobs)
    return jobs


def table(jobs: list[tuning.Job], best: int) -> pd.DataFrame:
    return pd.DataFrame([{**j._asdict(), "J": 1.0 + abs(j.config - best), "error": ""} for j in jobs])


def test_every_planner_has_the_same_runs_at_every_load_and_the_shards_split_them():
    jobs, count = tuning.jobs(), {}
    for j in jobs:
        count.setdefault((j.setting, j.arm), set()).add((j.config, j.workload))
    assert len(jobs) == len(set(jobs)) == len(tuning.LOADS) * 5 * 64 * 60
    assert len(count) == len(tuning.LOADS) * 5 and len({frozenset(v) for v in count.values()}) == 1
    assert sorted(j for i in range(7) for j in jobs[i::7]) == sorted(jobs)
    assert [tuning.SETTINGS[tuning.name_of(x)].load for x in tuning.LOADS] == list(tuning.LOADS)


def test_the_configurations_are_64_with_a_headroom_and_the_first_has_the_defaults():
    drawn, space = tuning.configurations(), tuning.knobs.arms.space(tuning.ARMS[0])
    assert len(drawn) == 64 and drawn[0] == tuning.knobs.arms.defaults(space) and drawn[0]["headroom"] == 1.0
    assert all(p.contains(c[p.name]) for c in drawn for p in space) and {len(c) for c in drawn} == {6}
    assert {tuning.knobs.arms.space(a) for a in tuning.ARMS} == {space}
    above = sum(c["headroom"] > 1.0 for c in drawn)
    assert 32 < above < 64, "most of the range is a margin, not its opposite"
    assert set(tuning.workloads()) < set(knobs.protocol.pick_workloads("tuning", h10.TUNING_WORKLOADS))


def test_a_tuning_run_is_scored_on_the_plant_that_follows_every_request(short_runs):
    heavy = tuning.name_of(max(tuning.LOADS))
    job = tuning.Job(heavy, "joint_told", 3, "pop002")
    ours, steps = tuning.run(job), h10.run(h10.Job("B load", "joint", 3, "pop002"))
    assert ours["error"] == "" and ours["J"] > 0 and ours["J"] != pytest.approx(steps["J"], abs=1e-9)
    assert {tuning.run(job._replace(arm=arm))["error"] for arm in tuning.ARMS} == {""}
    failed = tuning.run(job._replace(workload="no such one"))
    assert math.isnan(failed["J"]) and failed["error"]


def test_the_lowest_mean_is_chosen_and_a_configuration_that_failed_once_is_out(few_jobs):
    rows = table(few_jobs, best=1)
    chosen = tuning.choices(rows)
    first = tuning.name_of(tuning.LOADS[0])
    assert {pick["config"] for of in chosen.values() for pick in of.values()} == {1}
    assert chosen[first]["joint_unseen"]["params"] == tuning.configurations()[1]
    at = rows[(rows.setting == first) & (rows.arm == "joint_unseen") & (rows.config == 1)].index[0]
    rows.loc[at, "J"] = math.nan
    assert tuning.choices(rows)[first]["joint_unseen"]["config"] in (0, 2)
    assert tuning.choices(rows)[first]["joint_sees"]["config"] == 1


def test_shards_that_lack_a_run_are_refused_and_all_of_them_make_the_choice(few_jobs, tmp_path):
    rows = table(few_jobs, best=2)
    for i in range(3):
        (tmp_path / "shards" / str(i)).mkdir(parents=True)
        knobs.write_csv(rows[i::3], tmp_path / "shards" / str(i) / "rows.csv.gz")
    chosen = tuning.select(tmp_path / "shards", tmp_path / "out")
    assert {pick["config"] for of in chosen.values() for pick in of.values()} == {2}
    assert (tmp_path / "out" / "tuning.csv.gz").exists() and (tmp_path / "out" / "choices.json").exists()
    knobs.write_csv(rows[2::3].iloc[1:], tmp_path / "shards" / "2" / "rows.csv.gz")
    with pytest.raises(SystemExit, match="exactly once"):
        tuning.select(tmp_path / "shards", tmp_path / "other")
