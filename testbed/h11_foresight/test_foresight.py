"""The two planners that know something of the demand to come."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import foresight as fs  # noqa: E402

PLANT, KAPPA = fs.PLANT, fs.seven_arms.KAPPA
BASE = fs.seven_arms.DEMAND * fs.queue_twin.workloads.base_rps(PLANT)
STEPS = fs.queue_twin.STEPS
JUMP = np.where(np.arange(STEPS) < 121, 0.4 * BASE, 2.0 * BASE)


def by_hand(rates: list[float], first: int, r: int, c: float, line: float) -> tuple[float, float]:
    """One decision's time, one line, one request rate after the other, with the planners' own functions."""
    late = 0.0
    for step, rate in enumerate(rates):
        pods = first if step == 0 else r
        mu = fs.outlook.capacity(PLANT, pods, c)
        for _ in range(2):
            then = max(0.0, line + (rate - mu) * 5.0)
            late += rate * 5.0 * fs.outlook.late_share(PLANT, rate, pods, c, 0.5 * (line + then) / mu)
            line = then
    return late, line


@pytest.mark.parametrize("rate,r,c", [(5.0, 2, 0.5), (30.0, 3, 1.0), (60.0, 8, 0.25), (90.0, 1, 2.0)])
def test_the_share_of_late_requests_is_the_planners_own(rate, r, c):
    waits = np.array([0.0, 0.05, 0.2, 0.41, 0.413, 1.0])
    want = [fs.outlook.late_share(PLANT, rate, r, c, w) for w in waits]
    assert fs.late_shares(PLANT, rate, r, c, waits) == pytest.approx(want, abs=1e-12)


@pytest.mark.parametrize("first", [1, 3])
def test_one_decision_s_time_for_many_lines_is_that_of_each_line(first):
    lines, rates = np.array([0.0, 3.0, 50.0, 400.0]), [20.0, 70.0, 45.0]
    late, end = fs.passed(PLANT, rates, first, 3, 1.0, lines)
    for i, line in enumerate(lines):
        assert (late[i], end[i]) == pytest.approx(by_hand(rates, first, 3, 1.0, line))


def test_decisions_cover_the_run_from_the_planners_first_word_to_its_end():
    spans = fs.decisions(STEPS)
    assert spans[0] == (4, 7) and spans[-1][1] == STEPS
    assert all(a[1] == b[0] for a, b in zip(spans, spans[1:]))


def test_a_steady_demand_gets_the_allocation_that_the_model_holds_for_the_cheapest():
    rates = np.full(STEPS, BASE)
    arm = fs.Foresight(PLANT, rates, 1.0)
    fs.queue_twin.run(arm, PLANT, rates, 0, KAPPA)

    def for_a_step(pair: tuple[int, float]) -> float:
        late, _ = fs.passed(PLANT, [BASE], pair[0], *pair, np.zeros(1))
        return pair[0] * pair[1] * 10.0 / 3600.0 * PLANT.price_core_hr + KAPPA * late[0]

    assert {d["next"] for d in arm.log[3:-3]} == {min(fs.pairs(PLANT), key=for_a_step)}


def test_it_has_the_pods_before_the_load_comes_and_the_joint_planner_after():
    seer, joint = fs.Foresight(PLANT, JUMP, 1.1), fs.queue_twin.Planner("joint", True, 8, 1.1, KAPPA)
    kept = {arm: fs.queue_twin.run(arm, PLANT, JUMP, 0, KAPPA) for arm in (seer, joint)}
    assert kept[seer]["cores"][121] > 1.5 * kept[seer]["cores"][100]
    assert kept[joint]["cores"][121] == kept[joint]["cores"][100]
    assert kept[seer]["J"] < kept[joint]["J"]


def test_the_forecast_is_the_mean_of_what_can_come_after_what_was_seen():
    level, sigma, rng = np.full(8, 10.0), 0.4, np.random.default_rng(1)
    many = np.array([fs.queue_twin.workloads.noisy(level, sigma, rng) for _ in range(60_000)])
    high = many[np.abs(many[:, 3] / 13.0 - 1.0) < 0.05]
    said = fs.forecast(level, 13.0, 4, 7, sigma)
    assert said == pytest.approx(high[:, 4:7].mean(axis=0), rel=0.02)
    assert 13.0 > said[0] > said[1] > said[2] > 10.0


def test_without_noise_the_best_forecast_is_foresight():
    known, forecast = fs.Foresight(PLANT, JUMP, 1.0), fs.BestForecast(PLANT, JUMP, JUMP, 1e-9, 1.0)
    runs = [fs.queue_twin.run(arm, PLANT, JUMP, 0, KAPPA) for arm in (known, forecast)]
    assert runs[0]["J"] == pytest.approx(runs[1]["J"]) and runs[0]["cores"] == runs[1]["cores"]


def test_the_best_forecast_does_not_see_what_is_still_to_come():
    level = np.full(STEPS, BASE)
    other = np.concatenate([level[:100], 3.0 * level[100:]])
    arms = [fs.BestForecast(PLANT, rates, level, 0.2, 1.0) for rates in (level, other)]
    logs = []
    for arm, rates in zip(arms, (level, other)):
        fs.queue_twin.run(arm, PLANT, rates, 0, KAPPA)
        logs.append([d["next"] for d in arm.log if d["t_s"] <= 1000.0])
    assert logs[0] == logs[1] and len(logs[0]) == 33


def test_the_table_s_row_for_a_schedule_is_the_mean_over_the_same_routings_as_the_other_arms():
    schedule = {"number": 7, "shape": "step_up", "sigma": 0.2, "seed": 1_000_997}
    row = fs.expected(schedule, "foresight", 1.0, routings=2)
    rates = np.array(fs.h11_plan.demand(schedule)["rates"])
    runs = [fs.queue_twin.run(fs.Foresight(PLANT, rates, 1.0), PLANT, rates, seed, KAPPA)["J"] for seed in range(2)]
    assert row["number"] == 7 and row["arm"] == "foresight" and row["J"] == pytest.approx(np.mean(runs))


def test_the_report_names_every_arm_s_distance_and_what_was_chosen():
    of = pd.DataFrame([{"number": n, "arm": arm, "J": 1.0 + 0.1 * i + 0.01 * n, "cost": 1.0, "late": 1.0,
                        "sigma": sigma, "shape": ("ramp", "step_up")[n % 2]}
                       for n, sigma in enumerate((0.05, 0.05, 0.05, 0.05, 0.2, 0.2, 0.4, 0.4))
                       for i, arm in enumerate((*fs.LABELS, *fs.seven_arms.ARMS))])
    chosen = {s: {arm: [h] for arm in fs.LABELS} for s, h in (("0.05", 1.0), ("0.2", 1.1), ("0.4", 1.25))}
    text = fs.report(of, chosen, "eight schedules")
    assert all(label in text for label in (*fs.LABELS.values(), *fs.seven_arms.LABELS.values()))
    assert "Eight schedules" in text and "1.25" in text and "simulation" in text and "nan" not in text
    first = of[of["number"] == 0].set_index("arm")["J"]
    assert math.isclose(first["joint"] / first["foresight"], 1.2)
