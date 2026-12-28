"""What is fixed before H11's live runs: the tuned settings, the schedules, the twins' predictions."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import h11_plan as hp  # noqa: E402
import queue_twin  # noqa: E402
import seven_arms as sa  # noqa: E402

PLANT = hp.PLANT
SHAPES = queue_twin.workloads.all_shapes()
SETTINGS = {str(s): {**dict.fromkeys(sa.PLANNERS, [1.0]), **dict.fromkeys(("keda", "keda_vpa"), [1.0, 0.7, 0.0]),
                     "fixed": [1, 2.0]} for s in hp.SIGMAS}


def test_every_setting_of_every_arm_is_tried_on_the_same_demands():
    jobs = hp.tuning_jobs(PLANT)
    demands = {arm: Counter((j.sigma, j.shape, j.seed) for j in jobs if j.arm == arm) for arm in sa.ARMS}
    for arm, found in demands.items():
        assert set(found) == set(demands["joint"]) and set(found.values()) == {len(sa.candidates(arm, PLANT))}
    assert len(demands["joint"]) == len(hp.SIGMAS) * len(SHAPES) * len(hp.TUNING_SEEDS)


def test_the_shards_together_are_all_jobs():
    jobs = hp.tuning_jobs(PLANT)
    assert sorted(j for shard in range(20) for j in jobs[shard::20]) == sorted(jobs)


def rows(prices: dict[tuple, list[float]]) -> pd.DataFrame:
    return pd.DataFrame([{"arm": arm, "setting": setting, "sigma": 0.2, "shape": "ramp", "seed": seed, "J": j}
                         for (arm, setting), js in prices.items() for seed, j in enumerate(js)])


def test_the_setting_with_the_lowest_mean_wins_and_the_first_of_two_equals():
    tried = rows({("keda", "0.5 0.8 60"): [1.0, 5.0], ("keda", "1 0.7 0"): [2.0, 3.0], ("fixed", "3 0.5"): [2.0, 2.0],
                  ("fixed", "1 2"): [1.0, 3.0]})
    assert hp.choose(tried) == {"0.2": {"keda": [1.0, 0.7, 0.0], "fixed": [3.0, 0.5]}}


def test_a_setting_with_a_missing_run_is_refused():
    tried = rows({("keda", "0.5 0.8 60"): [1.0, 5.0], ("keda", "1 0.7 0"): [2.0]})
    with pytest.raises(ValueError, match="missing"):
        hp.choose(tried)


def test_one_job_gives_the_twins_run():
    job = hp.Job("keda", (1.0, 0.7, 0.0), 0.2, "ramp", 300000)
    row = hp.tried(job)
    load = queue_twin.demand("ramp", 0.2, 300000, PLANT, sa.DEMAND)
    found = queue_twin.run(sa.in_twin(job.arm, job.setting, PLANT), PLANT, load, 300000, sa.KAPPA)
    assert row["J"] == found["J"] and row["setting"] == "1 0.7 0" and hp.numbers_of(row["setting"]) == [1.0, 0.7, 0.0]


def test_a_plan_has_every_cell_equally_often_and_the_orders_in_turn():
    plan = hp.plan("a test", SETTINGS, 4, np.random.default_rng(7))
    schedules = plan["schedules"]
    assert [s["number"] for s in schedules] == list(range(72))
    assert set(Counter((s["shape"], s["sigma"]) for s in schedules).values()) == {4}
    used = Counter(tuple(s["order"]) for s in schedules)
    assert set(used) == set(sa.ORDERS) and max(used.values()) - min(used.values()) <= 1
    assert len({s["seed"] for s in schedules}) == 72 and min(s["seed"] for s in schedules) > max(hp.TUNING_SEEDS)
    assert plan == json.loads(json.dumps(plan)) == hp.plan("a test", SETTINGS, 4, np.random.default_rng(7))
    assert (plan["kappa"], plan["demand"], plan["seconds"]) == (sa.KAPPA, sa.DEMAND, 2400.0)


def test_a_schedules_demand_is_the_twins():
    schedule = hp.plan("a test", SETTINGS, 1, np.random.default_rng(7))["schedules"][5]
    asked = hp.demand(schedule)
    assert asked["rates"] == queue_twin.demand(schedule["shape"], schedule["sigma"], schedule["seed"], PLANT,
                                               sa.DEMAND).tolist()
    assert {k: asked[k] for k in ("shape", "sigma", "seed")} == {k: schedule[k] for k in ("shape", "sigma", "seed")}


def test_both_twins_say_what_they_expect_of_every_run():
    plan = hp.plan("a test", SETTINGS, 1, np.random.default_rng(7))
    said = hp.expected(plan["schedules"][0], "keda", SETTINGS["0.05"]["keda"])
    assert said["J"] == pytest.approx(said["cost"] + sa.KAPPA * said["late"]) and said["J_sd"] >= 0
    assert said["J_forgets"] == pytest.approx(said["cost_forgets"] + sa.KAPPA * said["late_forgets"])
    assert (said["number"], said["arm"]) == (0, "keda") and said["J"] != said["J_forgets"]


def test_the_check_of_the_machinery_asks_for_three_times_the_base_rate_for_a_while():
    rates = hp.smoke_demand()["rates"]
    assert len(rates) == 42 and max(rates) == pytest.approx(3 * rates[0], abs=1e-3) and rates[0] == rates[-1]
