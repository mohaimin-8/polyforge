"""H12's committed choices, round by round, against the committed tuning runs that they have to follow from."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Mapping

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis"), str(HERE.parent / "plant2")]
import queue_design  # noqa: E402
import queue_effort as effort  # noqa: E402
import queue_refine as refine  # noqa: E402
import queue_settle as settle  # noqa: E402
import queue_tuning as tuning  # noqa: E402
import queue_zoom as zoom  # noqa: E402

QUEUE = HERE / "queue"
RUNS = 64 * 60 + 12 * 60 + 64 * 15 + 8 * 45 + 2 * 12 * 60       # of every planner at every load, over the five rounds


def held(name: str) -> dict:
    return json.loads((QUEUE / name).read_text(encoding="utf-8"))


def assert_same(made: Mapping, committed: Mapping) -> None:
    """The same configurations; their mean J up to the last digits, which another machine may round differently."""
    assert {s: {a: p["params"] for a, p in of.items()} for s, of in made.items()} == \
           {s: {a: p["params"] for a, p in of.items()} for s, of in committed.items()}
    for setting, of in committed.items():
        for arm, pick in of.items():
            assert made[setting][arm]["tuning_J"] == pytest.approx(pick["tuning_J"], rel=1e-12)


def test_the_first_choices_follow_from_the_96000_runs():
    rows = tuning.read_rows(QUEUE / tuning.TUNING)
    assert len(rows) == len(tuning.jobs()) and (rows.error == "").all()
    assert_same(tuning.choices(rows), held(tuning.CHOICES))


def test_the_second_round_follows_from_the_first_and_its_runs():
    rows = tuning.read_rows(QUEUE / refine.REFINING)
    assert len(rows) == len(refine.jobs()) and (rows.error == "").all()
    made = refine.refined(rows, held(tuning.CHOICES))
    assert_same(made, held(refine.REFINED))
    ends = {refine.GRID[0], refine.GRID[-1]}
    assert not ends & {p["params"]["headroom"] for of in made.values() for p in of.values()}, "a choice at the end"


def test_the_third_round_follows_from_the_second_and_its_runs():
    looked, last = tuning.read_rows(QUEUE / zoom.LOOKED.name), tuning.read_rows(QUEUE / zoom.ZOOMED)
    assert (looked.error == "").all() and (last.error == "").all()
    assert sorted(zoom.best_ones(looked)) == sorted(tuning.Job(*key) for key in
                                                    last[[*tuning.Job._fields]].itertuples(index=False, name=None))
    assert_same(zoom.chosen(looked, last, held(refine.REFINED)), held(zoom.CHOSEN))


@pytest.mark.parametrize("number", settle.ROUNDS)
def test_each_later_round_follows_from_the_one_before_and_its_runs(number):
    rows, standing = tuning.read_rows(QUEUE / settle.runs_of(number)), settle.what_stands(number)
    assert len(rows) == len(settle.jobs(standing)) and (rows.error == "").all()
    assert_same(settle.settled(rows, standing), held(settle.choices_of(number)))


def test_only_the_last_round_gained_less_than_the_margin_of_the_tests():
    *before, last = [settle.largest_fall(held(settle.choices_of(number))) for number in settle.ROUNDS]
    assert last < 0.02 < min(before)


def test_the_report_on_the_rounds_is_of_these_choices():
    rounds = [held(name) for name in effort.ROUNDS]
    assert effort.REPORT.read_text(encoding="utf-8") == effort.report(rounds, tuning.read_rows(zoom.LOOKED))


def test_every_planner_had_the_same_effort_at_every_load():
    names = (tuning.TUNING, refine.REFINING, zoom.LOOKED.name, zoom.ZOOMED,
             *(settle.runs_of(number) for number in settle.ROUNDS))
    rounds = [tuning.read_rows(QUEUE / name) for name in names]
    runs = sum(rows.groupby(["setting", "arm"]).size() for rows in rounds)
    assert len(runs) == 25 and set(runs) == {RUNS}


def test_the_design_holds_the_last_choices():
    last = held(settle.choices_of(settle.ROUNDS[-1]))
    assert json.loads(queue_design.DESIGN.read_text(encoding="utf-8")) == queue_design.design(last)
