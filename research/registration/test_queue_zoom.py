"""H12's third tuning round: new configurations for every planner at every load, near the better headroom."""

from __future__ import annotations

import dataclasses
import json
import math
import sys
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis"), str(HERE.parent / "plant2")]
import exploratory_knobs as knobs  # noqa: E402
import queue_tuning as tuning  # noqa: E402
import queue_zoom as zoom  # noqa: E402

STANDING_J, STANDING_H = 1.0, 0.5
HEAVY = tuning.name_of(max(tuning.LOADS))
tuning.queue_sight.register()
SPACE = {p.name: p for p in tuning.knobs.arms.space(tuning.ARMS[0])}


@pytest.fixture
def standing() -> dict:
    """What a second round left: one configuration for everybody."""
    params = {**tuning.configurations()[3], "headroom": STANDING_H}
    return {s: {a: {"tuning_J": STANDING_J, "params": params} for a in tuning.ARMS} for s in tuning.SETTINGS}


def table(jobs: list[tuning.Job], best: int, at_best: float) -> pd.DataFrame:
    """Runs whose J is `at_best` for one configuration and grows with the distance from it."""
    return pd.DataFrame([{**j._asdict(), "J": at_best + 0.01 * abs(j.config - best), "error": ""} for j in jobs])


def test_the_configurations_are_new_and_their_headrooms_lie_near_the_one_that_stands(standing):
    params = standing[HEAVY]["joint_told"]["params"]
    made = [zoom.configuration(params, i) for i in range(zoom.CONFIGS)]
    others = [{k: v for k, v in c.items() if k != "headroom"} for c in made]
    before = [{k: v for k, v in c.items() if k != "headroom"} for c in tuning.configurations()]
    assert len(made) == 64 and not any(c in before for c in others) and len({str(c) for c in others}) == 64
    assert all(SPACE[k].contains(v) for c in others for k, v in c.items())
    assert all(STANDING_H / zoom.WITHIN <= c["headroom"] <= STANDING_H * zoom.WITHIN for c in made)
    assert 20 < sum(c["headroom"] < STANDING_H for c in made) < 44, "about as many below as above"


@pytest.mark.parametrize("drawn, times", [(0.7, 1 / 1.5), (4.0, 1.5), (math.sqrt(0.7 * 4.0), 1.0)])
def test_a_drawn_headroom_keeps_its_place_in_the_range(drawn, times):
    assert zoom.near(drawn, 0.8) == pytest.approx(0.8 * times, rel=1e-5)


def test_the_first_look_has_every_configuration_on_15_workloads_and_the_shards_split_it():
    jobs = zoom.first_look()
    assert len(jobs) == len(set(jobs)) == 5 * 5 * 64 * 15
    assert {j.workload for j in jobs} < set(tuning.workloads()) and len({j.workload for j in jobs}) == 15
    shares = [tuning.share(jobs, i, 40) for i in range(40)]
    assert sorted(j for s in shares for j in s) == sorted(jobs) and len({len(s) for s in shares}) == 1


def test_the_best_eight_of_each_planner_go_on_to_the_other_workloads():
    rows = table(zoom.first_look(), best=20, at_best=0.5)
    jobs = zoom.best_ones(rows)
    assert len(jobs) == len(set(jobs)) == 5 * 5 * 8 * 45
    assert {j.config for j in jobs} == set(range(16, 24)), "of two that are as good the first drawn"
    assert {j.workload for j in jobs} | {j.workload for j in zoom.first_look()} == set(tuning.workloads())
    assert not {j.workload for j in jobs} & {j.workload for j in zoom.first_look()}
    at = rows[(rows.setting == HEAVY) & (rows.arm == "joint_told") & (rows.config == 20)].index[0]
    rows.loc[at, "J"] = math.nan
    assert 20 not in {j.config for j in zoom.best_ones(rows) if (j.setting, j.arm) == (HEAVY, "joint_told")}


def test_a_run_has_the_new_configuration(standing, monkeypatch):
    whole = knobs.run_of
    monkeypatch.setattr(knobs, "run_of", lambda *a: dataclasses.replace(whole(*a), steps=25))
    row = zoom.run(tuning.Job(HEAVY, "joint_told", 7, "pop002"), standing)
    params = zoom.configuration(standing[HEAVY]["joint_told"]["params"], 7)
    assert row["error"] == "" and row["J"] == tuning.scored(HEAVY, "joint_told", params, "pop002")["J"]


def test_the_lowest_mean_over_all_60_wins_and_what_stood_stays_if_nothing_is_better(standing):
    looked = table(zoom.first_look(), best=20, at_best=0.5)
    best = table(zoom.best_ones(looked), best=22, at_best=0.5)
    made = zoom.chosen(looked, best, standing)[HEAVY]["joint_told"]
    both = pd.concat([looked, best])
    mean = both[(both.setting == HEAVY) & (both.arm == "joint_told")].groupby("config").J.agg(["mean", "size"])
    mean = mean[mean["size"] == 60]["mean"]
    assert made["tuning_J"] == pytest.approx(mean.min()) and made["draw"] == mean.idxmin() == 22
    assert made["params"] == zoom.configuration(standing[HEAVY]["joint_told"]["params"], 22)
    assert made["before"] == {"headroom": STANDING_H, "tuning_J": STANDING_J}
    worse = zoom.chosen(looked.assign(J=looked.J + 1), best.assign(J=best.J + 1), standing)[HEAVY]["joint_told"]
    assert worse["params"] == standing[HEAVY]["joint_told"]["params"] and worse["draw"] is None
    assert worse["tuning_J"] == STANDING_J


def test_the_two_steps_write_their_rows_and_the_choice_and_refuse_a_table_that_lacks_a_run(
        standing, tmp_path, monkeypatch):
    (tmp_path / "refined.json").write_text(json.dumps(standing), encoding="utf-8")
    monkeypatch.setattr(zoom, "STANDING", tmp_path / "refined.json")
    monkeypatch.setattr(zoom, "LOOKED", tmp_path / "queue" / "looked.csv.gz")
    looked = table(zoom.first_look(), best=20, at_best=0.5)
    for step, rows in (("first", looked), ("last", table(zoom.best_ones(looked), best=22, at_best=0.5))):
        (tmp_path / step).mkdir()
        knobs.write_csv(rows.iloc[1:], tmp_path / step / "a.csv.gz")
        last = ["--best"] if step == "last" else []
        with pytest.raises(SystemExit, match="exactly once"):
            zoom.main(["select", *last, "--rows", str(tmp_path / step), "--out", str(tmp_path / "queue")])
        knobs.write_csv(rows.iloc[:1], tmp_path / step / "b.csv.gz")
        assert zoom.main(["select", *last, "--rows", str(tmp_path / step), "--out", str(tmp_path / "queue")]) == 0
    made = json.loads((tmp_path / "queue" / zoom.CHOSEN).read_text(encoding="utf-8"))
    assert {pick["draw"] for of in made.values() for pick in of.values()} == {22}
    assert (tmp_path / "queue" / zoom.ZOOMED).exists()
