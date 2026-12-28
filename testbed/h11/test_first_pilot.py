"""The first hosted pilot beside both twins."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import first_pilot as fp  # noqa: E402


def test_every_run_of_the_pilot_is_there_and_counts():
    runs = fp.live_runs()
    assert len(runs) == 72 and runs["J"].notna().all() and set(runs["arm"]) == set(fp.NAMES)
    assert runs["kind"].value_counts().to_dict() == {"Neoverse-N2": 52, "Neoverse-V3": 20}


@pytest.mark.parametrize("arm", ["A3", "A1"])
def test_both_twins_run_an_arm_on_the_calibration_of_its_machine(arm):
    of = {fp.kind(j): j for j in fp.jobs() if j.arm == arm}
    calibrated, other = (fp.expected(of[k], draws=1) for k in ("Neoverse-V3", "Neoverse-N2"))
    assert calibrated["J_one"] == calibrated["J_holds"] != calibrated["J_forgets"]
    assert other["J_one"] != other["J_holds"] and 0 < other["attainment_holds"] <= 1


def test_an_arm_goes_by_the_calibration_that_it_was_given():
    told = []

    class Arm:
        def act(self, *what):
            told.append(what)
    given = fp.qt.service_plant.from_calibration(fp.GIVEN)
    fp.Believes(Arm(), given).act("cluster", 40.0, "the machine's own plant")
    assert told == [("cluster", 40.0, given)]


def test_the_report_says_which_twin_ranked_the_runs_better():
    rng = np.random.default_rng(1)
    rows = [{"setting": f"w{w} s0.2", "schedule": k, "arm": arm, "J": (j := base * rng.lognormal(0, 0.5)),
             "J_holds": j * 1.1, "J_forgets": rng.lognormal(0, 0.5), "attainment": 0.9, "attainment_holds": 0.9,
             "attainment_forgets": 0.95} for w in (1, 2) for k in (0, 1) for arm, base in zip(fp.NAMES, (1, 2, 1, 1))]
    rows = [{**r, "J_one": 1.3 * r["J"], "kind": "Neoverse-N2" if r["schedule"] else "Neoverse-V3"} for r in rows]
    lines = fp.agreement(pd.DataFrame(rows))
    assert "| all | 16 |" in lines[2] and "+1.00" in lines[2]
    assert fp.ratio_rows(pd.DataFrame(rows))[2].startswith("| per-knob against joint |")
    said = fp.one_for_all(pd.DataFrame(rows))
    assert said.startswith("2 of the 4 machines") and said.endswith("is 30%, not 10%.")


@pytest.mark.parametrize("name", list("123456"))
def test_the_report_tells_every_defect_and_its_cure(name):
    assert f"{name}. " in fp.DEFECTS
