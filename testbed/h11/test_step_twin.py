"""The twin that forgets, with H11's arms: H8's step model, and nothing waits from one step to the next."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import queue_twin as qt  # noqa: E402
import seven_arms as sa  # noqa: E402
import step_twin as st  # noqa: E402

PLANT = qt.service_plant.from_calibration(HERE.parent / "hvpa_hosted" / "calibration" / "calibration.json")
SETTING = {**dict.fromkeys(sa.PLANNERS, (1.0,)), **dict.fromkeys(("keda", "keda_vpa"), (1.0, 0.7, 0.0)),
           "fixed": (1, 2.0)}


def test_a_fixed_plan_costs_what_h8s_twin_says():
    load = qt.demand("burst_train", 0.2, 5, PLANT, 0.6)
    here = st.run(qt.Fixed(3, 0.5), PLANT, load, kappa=qt.lattice.KAPPA)
    h8 = qt.twin.run(qt.twin.Static(3, 0.5), PLANT, load)
    assert (here["J"], here["cost"], here["attainment"]) == pytest.approx((h8["J"], h8["cost"], h8["attainment"]))


def test_a_burst_leaves_nothing_behind():
    burst, calm = np.array([60.0] * 3 + [10.0] * 12), np.full(12, 10.0)
    here, alone = (st.run(qt.Fixed(1, 1.0), PLANT, load, 2e-5) for load in (burst, calm))
    assert here["late"] - alone["late"] == pytest.approx(3 * PLANT.step(60.0, [1.0], 10.0)["late"])
    assert qt.run(qt.Fixed(1, 1.0), PLANT, burst, 1)["late"] > 1.5 * here["late"]


def test_a_planner_reads_the_requests_that_the_step_model_has_in_the_service():
    seen = []

    class Reads(qt.Planner):
        def choose(self, plant, s):
            seen.append(s.waiting)
            return (1, 1.0), {}

    st.run(Reads("joint", True, 8, 1.0, 2e-5), PLANT, np.full(12, 10.0), 2e-5)
    mean = PLANT.step(10.0, [1.0], 10.0)["mean_s"]
    assert seen[-1] == pytest.approx(10.0 * mean) and 0.4 < seen[-1] < 1.0


@pytest.mark.parametrize("arm", sa.ARMS)
def test_every_arm_runs_and_both_twins_agree_where_nothing_waits(arm):
    load = np.full(60, 6.0)
    here, holding = (f(sa.in_twin(arm, SETTING[arm], PLANT)) for f in (
        lambda a: st.run(a, PLANT, load, sa.KAPPA), lambda a: qt.run(a, PLANT, load, 1, sa.KAPPA)))
    assert here["requests"] == holding["requests"] == 3600
    assert here["attainment"] == pytest.approx(holding["attainment"], abs=0.06)
    assert here["cost"] == pytest.approx(holding["cost"], rel=0.25)
