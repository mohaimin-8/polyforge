"""H11's decisions made again from their logs: when the sight of the waiting requests changes one, and when not."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sight  # noqa: E402
from sight import outlook  # noqa: E402

MAIN = sight.H11 / "main"
CALM = {"rate": 14.0, "waiting": 0.0, "ready": 2, "replicas": 2, "cpu": 0.5}


def decided(arm: str, **seen) -> dict:
    """A log's line as the planner of this arm would have written it."""
    at = {**CALM, **seen}
    return {**at, "next": list(sight.chosen(outlook.Seen(**at), sight.seven_arms.PLANNERS[arm].remembers))}


@pytest.mark.parametrize("arm", sight.ASKED)
def test_where_nothing_waits_the_sight_changes_nothing(arm):
    row = sight.asked(arm, decided(arm))
    assert row["turned"] is False and row["too_many"] is False and row["waiting"] == 0.0


@pytest.mark.parametrize("arm", sight.ASKED)
def test_a_long_line_changes_the_decision_of_the_planner_that_sees_it(arm):
    row = sight.asked(arm, decided(arm, waiting=300.0))
    assert row["turned"] is True and row["too_many"] is True and row["apart"] is True


def test_a_decision_that_does_not_follow_from_its_log_is_refused():
    wrong = {**decided("joint"), "next": [8, 0.25]}
    with pytest.raises(ValueError, match="does not follow"):
        sight.asked("joint", wrong)


def test_the_first_live_schedules_come_out_as_they_were_logged():
    plan = json.loads((sight.H11 / "main_plan.json").read_text(encoding="utf-8"))
    rows = sight.live({**plan, "schedules": plan["schedules"][:3]}, MAIN / "runs")
    assert set(rows.arm) == set(sight.ASKED) and rows.groupby(["number", "arm"]).size().between(75, 80).all()


def test_the_twin_is_asked_the_same_as_the_service():
    plan = json.loads((sight.H11 / "main_plan.json").read_text(encoding="utf-8"))
    first = plan["schedules"][0]
    rows = sight.in_twin((first, "joint", plan["settings"][f"{first['sigma']:g}"]["joint"]))
    assert len(rows) == 79 and set(rows[0]) == {"number", "sigma", "arm", "waiting", "too_many", "turned", "apart"}


def test_the_report_counts_decisions_and_runs_that_the_sight_leaves_alone():
    rows = pd.DataFrame([{"number": n, "sigma": 0.2, "arm": arm, "waiting": 1.0, "too_many": n == 1 and k > 2,
                          "turned": n == 0 and arm == "joint" and k == 0, "apart": False}
                         for n in range(4) for arm in sight.ASKED for k in range(5)])
    text = sight.report({"live": rows, "twin": rows})
    assert "All 40 live decisions" in text and "**The sight of the waiting requests changes 2.5% of them**" in text
    assert "and not one in 7 of the 8 runs" in text
    assert "| live | joint | all | 20 | 10.0% | 5.0% | 0.0% | 1 | 1 |" in text


def test_what_the_twin_had_expected_is_h11s_number():
    lines = (MAIN / "H11.md").read_text(encoding="utf-8").splitlines()
    (claim,) = [line for line in lines if line.startswith("| **H11d**")]
    assert claim.split(" | ")[-2] == "+7.2%" and "to cost 7.2% more" in (HERE / "SIGHT.md").read_text(encoding="utf-8")


def test_a_line_is_gone_if_the_next_decision_of_the_same_run_finds_none():
    rows = pd.DataFrame({"arm": "joint", "number": [0] * 5 + [1] * 2, "too_many": [0, 1, 1, 0, 1, 0, 1]})
    rows["too_many"] = rows.too_many.astype(bool)
    assert sight.gone_next(rows).tolist() == [False, True]
