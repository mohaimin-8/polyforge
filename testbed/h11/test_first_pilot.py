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


def test_both_twins_run_an_arm_from_where_the_live_one_began():
    job = next(j for j in fp.jobs() if j.arm == "A3")
    both = fp.expected(job, draws=1)
    assert both["J_holds"] > 0 and both["J_forgets"] > 0 and both["J_holds"] != both["J_forgets"]
    pair = fp.expected(job._replace(arm="A1"), draws=1)
    assert 0 < pair["attainment_holds"] <= 1


def test_the_report_says_which_twin_ranked_the_runs_better():
    rng = np.random.default_rng(1)
    rows = [{"setting": f"w{w} s0.2", "schedule": k, "arm": arm, "J": (j := base * rng.lognormal(0, 0.5)),
             "J_holds": j * 1.1, "J_forgets": rng.lognormal(0, 0.5), "attainment": 0.9, "attainment_holds": 0.9,
             "attainment_forgets": 0.95} for w in (1, 2) for k in (0, 1) for arm, base in zip(fp.NAMES, (1, 2, 1, 1))]
    lines = fp.agreement(pd.DataFrame(rows))
    assert "| all | 16 |" in lines[2] and "+1.00" in lines[2]
    assert fp.ratio_rows(pd.DataFrame(rows))[2].startswith("| per-knob against joint |")


@pytest.mark.parametrize("name", list("12345"))
def test_the_report_tells_every_defect_and_its_cure(name):
    assert f"{name}. " in fp.DEFECTS
