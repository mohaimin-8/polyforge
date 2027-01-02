"""H12's tuning in tables: the expected best of k draws against every subset, and the rounds against their files."""

from __future__ import annotations

import sys
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis"), str(HERE.parent / "plant2")]
import queue_effort as effort  # noqa: E402
import queue_tuning as tuning  # noqa: E402

LOADS, ARMS = list(tuning.SETTINGS), tuning.ARMS


@pytest.fixture
def looked() -> pd.DataFrame:
    """A made-up first look of six configurations on three workloads."""
    rng = np.random.default_rng(3)
    return pd.DataFrame([
        {"setting": s, "arm": a, "config": c, "workload": w, "error": "", "J": 0.3 + 0.01 * (i + c + 2 * rng.random())}
        for s in LOADS for i, a in enumerate(ARMS) for c in range(6) for w in ("pop1", "pop2", "pop3")])


@pytest.fixture
def rounds() -> list[dict]:
    """Two rounds, of which the second took a tenth from `told` and nothing from the others."""
    first = {s: {a: {"tuning_J": 1.0 + i, "params": {"headroom": 0.7}} for i, a in enumerate(ARMS)} for s in LOADS}
    told = ARMS[1]
    second = {s: {**of, told: {"tuning_J": 0.9 * of[told]["tuning_J"], "params": {"headroom": 0.5}}}
              for s, of in first.items()}
    return [first, second]


@pytest.mark.parametrize("k", [1, 2, 3, 5, 6])
def test_the_expected_best_is_the_mean_lowest_over_every_subset(k):
    js = [0.5, 0.31, 0.9, 0.31, 0.72, 0.44]
    assert effort.expected_best(js, k) == pytest.approx(np.mean([min(s) for s in combinations(js, k)]))


def test_one_draw_gives_the_mean_and_all_of_them_the_best():
    js = np.random.default_rng(0).random(64)
    assert effort.expected_best(js, 1) == pytest.approx(js.mean()) and effort.expected_best(js, 64) == js.min()


def test_what_the_sight_is_worth_compares_the_expected_best_of_the_two_planners_with_one_law(looked):
    table = effort.by_effort(looked, (1, 6))
    unseen, told, _, ahead, sees = ARMS
    means = looked.groupby(["setting", "arm", "config"]).J.mean()
    for load in LOADS:
        best = {a: means[load, a].min() for a in ARMS}
        every = {a: means[load, a].mean() for a in ARMS}
        assert table.loc[(load, "the plant's"), 6] == pytest.approx(100 * (best[ahead] / best[sees] - 1))
        assert table.loc[(load, "the registered"), 1] == pytest.approx(100 * (every[unseen] / every[told] - 1))


def test_a_configuration_that_failed_once_is_no_draw(looked):
    broken = looked.assign(J=looked.J.where(looked.config != 0, np.nan))
    assert effort.by_effort(broken, (5,)).notna().all(axis=None)


def test_the_report_has_every_choice_after_every_round_and_the_last_rounds_largest_fall(rounds, looked):
    text = effort.report(rounds, looked, (1, 2, 6))
    for load in LOADS:
        assert f"| {load} | told | 2.0000 | 1.8000 | 0.50 |" in text
        assert f"| {load} | sees | 5.0000 | 5.0000 | 0.70 |" in text
    assert "10.0%" in text and "nan" not in text
