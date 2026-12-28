"""The search for plans that are better than the planner's with foresight."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import foresight as fs  # noqa: E402
import foresight_search as search  # noqa: E402

BASE = fs.seven_arms.DEMAND * fs.queue_twin.workloads.base_rps(fs.PLANT)
SHORT = np.concatenate([np.full(24, 0.5 * BASE), np.full(24, 2.0 * BASE)])
DECISIONS = len(fs.decisions(len(SHORT)))


def test_a_written_down_plan_costs_what_it_cost_when_it_was_made():
    planner = fs.Foresight(fs.PLANT, SHORT, 1.0)
    made = fs.queue_twin.run(planner, fs.PLANT, SHORT, 3, fs.seven_arms.KAPPA)
    assert search.cost([d["next"] for d in planner.log], SHORT, (3,)) == pytest.approx(made["J"], abs=1e-15)


def test_every_neighbour_fits_on_the_node_and_is_another_allocation():
    for pair in fs.pairs(fs.PLANT):
        found = search.near(pair)
        assert found and pair not in found and set(found) <= set(fs.pairs(fs.PLANT))


def test_the_cpu_moves_by_one_level_at_a_time_in_and_out_of_a_block():
    plan = [(2, 0.5), (2, 0.5), (3, 1.0), (3, 1.0)]
    assert search.legal(plan, 0, 1) and search.legal(plan, 2, 4)
    assert not search.legal([(1, 2.0), *plan[1:]], 0, 1)                    # the run begins with half a core per pod
    assert not search.legal([(2, 0.5), (6, 0.25), *plan[2:]], 1, 2)         # and a quarter is two levels from one


def test_the_search_betters_a_plan_that_never_scales_and_keeps_it_legal():
    start = [(2, 0.5)] * DECISIONS
    found = search.improve(start, SHORT)
    assert found.J == pytest.approx(search.cost(found.plan, SHORT, (search.SEED,)))
    assert found.J < 0.9 * search.cost(start, SHORT, (search.SEED,)) and found.moves > 0
    assert all(search.legal(found.plan, i, i + 1) for i in range(DECISIONS)) and start == [(2, 0.5)] * DECISIONS


def test_the_report_gives_the_mean_gain_and_its_spread():
    rows = pd.DataFrame({"number": [0, 1], "shape": ["ramp", "step_up"], "sigma": [0.05, 0.4], "J": [1.0, 2.0],
                         "J_searched": [0.9, 2.0], "moves": [4, 0], "passes": [2, 1]})
    text = search.report(rows, "two schedules")
    assert "two schedules" in text and "5.1%" in text and "0.0% to 10.0%" in text and "simulation" in text
