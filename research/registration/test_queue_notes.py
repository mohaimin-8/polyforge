"""QUEUE_NOTES.md quotes the runs and the two reports of H12 as they are."""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
NOTES = " ".join((HERE / "QUEUE_NOTES.md").read_text(encoding="utf-8").split())
LOADS = (1, 2, 4, 8, 16)
WORTH = re.compile(r"([+-][\d.]+)% \[([+-][\d.]+), ([+-][\d.]+)\]")


@pytest.fixture(scope="module")
def j() -> pd.DataFrame:
    """J of every arm, a row per load and workload."""
    runs = pd.read_csv(HERE / "queue" / "runs.csv.gz", usecols=["setting", "arm", "workload", "J"],
                       float_precision="round_trip")
    return runs.assign(load=runs.setting.str.removeprefix("load ").astype(int)).pivot(
        index=["load", "workload"], columns="arm", values="J")


def differences(report: str) -> dict[tuple[str, str], list[tuple[float, ...]]]:
    """{(planner, over): [(extra cost in %, low, high) per load]} of a report's table."""
    lines = (HERE / "queue" / report).read_text(encoding="utf-8").splitlines()
    rows = [[c.strip() for c in line.strip("|").split(" | ")] for line in lines if len(WORTH.findall(line)) == 5]
    return {(r[0], r[1]): [tuple(map(float, WORTH.fullmatch(c).groups())) for c in r[3:]] for r in rows}


def test_the_table_holds_both_rounds_as_their_reports_give_them():
    trial, registered = differences("explored/EXPLORED.md"), differences("SCORE.md")
    assert len(trial) == 7 and set(trial) == set(registered)
    cells = lambda worth: " | ".join(f"{m:+.1f} [{low:+.1f}, {high:+.1f}]" for m, low, high in worth)    # noqa: E731

    for pair in trial:
        assert f"| trial | {cells(trial[pair])} |" in NOTES
        assert f"| **H12** | {cells(registered[pair])} |" in NOTES


def test_the_largest_move_between_the_rounds_is_the_one_the_notes_name():
    trial, registered = differences("explored/EXPLORED.md"), differences("SCORE.md")
    moves = [abs(a[0] - b[0]) for pair in trial for a, b in zip(trial[pair], registered[pair])]

    assert f"difference moved by more than {max(moves):.1f} points" in NOTES


def test_the_workloads_on_which_the_planner_without_the_sight_is_worse(j):
    worse = [int((j.loc[load, "joint_ahead"] > j.loc[load, "joint_sees"]).sum()) for load in LOADS]

    assert "on {}, {}, {}, {} and {} of the 400 workloads".format(*worse) in NOTES


def test_no_planner_without_the_sight_beats_the_best_fixed_plan_and_the_others_do_from_four_times_on(j):
    mean = j.groupby(level="load").mean()

    assert (mean[["joint_unseen", "joint_fresh", "joint_ahead"]].gt(mean["static"], axis=0)).all(axis=None)
    told = mean[["joint_told", "joint_sees"]].lt(mean["static"], axis=0)
    assert told.loc[[4, 8, 16]].all(axis=None) and not told.loc[[1, 2]].any(axis=None)
