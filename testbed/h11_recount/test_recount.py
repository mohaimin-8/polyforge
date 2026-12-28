"""The second count of H11: its statistics against known values, its reading of a run, and the pilot counted again."""

from __future__ import annotations

import copy
import json
import math
import random
import sys
from pathlib import Path

import pytest
from scipy import stats

HERE = Path(__file__).resolve().parent
H11 = HERE.parent / "h11"
sys.path.insert(0, str(HERE))

import recount as rc  # noqa: E402


@pytest.fixture(scope="module")
def pilot():
    plan = json.loads((H11 / "pilot_plan.json").read_text(encoding="utf-8"))
    return plan, rc.read_runs(H11 / "pilot" / "runs", plan)


# --- statistics ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("t,df", [(0.0, 5), (2.0, 17), (-1.3, 71), (4.5, 71), (0.7, 1), (30.0, 71)])
def test_the_t_distribution_s_tail_is_scipy_s(t, df):
    assert rc.t_tail(t, df) == pytest.approx(stats.t.sf(t, df), rel=1e-9)


def test_the_quantile_inverts_the_tail():
    assert rc.t_quantile(0.975, 71) == pytest.approx(stats.t.ppf(0.975, 71), abs=1e-9)
    assert rc.t_quantile(0.95, 17) == pytest.approx(stats.t.ppf(0.95, 17), abs=1e-9)


def test_a_claim_of_more_is_the_one_sided_paired_t_test():
    d = [random.Random(k).gauss(0.05, 0.2) for k in range(72)]
    assert rc.p_more(d) == pytest.approx(stats.ttest_1samp(d, 0.0, alternative="greater").pvalue, rel=1e-9)


def test_equality_needs_both_one_sided_tests():
    d = [random.Random(k).gauss(0.03, 0.1) for k in range(72)]
    m = math.log(1.1)
    both = (stats.ttest_1samp(d, -m, alternative="greater").pvalue, stats.ttest_1samp(d, m, alternative="less").pvalue)
    assert rc.p_equal(d) == pytest.approx(max(both), rel=1e-9)


def test_holm_goes_down_the_ordered_p_values_and_never_back():
    assert rc.holm({"a": 0.01, "b": 0.04, "c": 0.03, "d": 0.005}) == pytest.approx(
        {"d": 0.02, "a": 0.03, "c": 0.06, "b": 0.06})
    assert rc.holm({"a": 0.9, "b": 0.8}) == {"a": 1.0, "b": 1.0}


def test_the_rank_correlation_shares_tied_ranks():
    a, b = [1.0, 2.0, 2.0, 3.0, 5.0, 4.0], [2.0, 1.0, 4.0, 4.0, 6.0, 5.0]
    assert rc.spearman(a, b) == pytest.approx(stats.spearmanr(a, b).statistic, rel=1e-12)


# --- one run ---------------------------------------------------------------------------------------------------------

def test_the_cores_are_added_up_from_one_look_to_the_next_inside_the_load():
    readings = [[-1.0, 1, 1, 1.0, 0], [4.0, 1, 1, 1.0, 0], [10.0, 2, 2, 3.0, 0], [21.0, 1, 1, 0.5, 0]]
    assert rc.core_seconds(readings, 20.0) == pytest.approx(1.0 * 10 + 3.0 * 10)
    with pytest.raises(ValueError, match="end"):
        rc.core_seconds(readings, 40.0)
    with pytest.raises(ValueError, match="start"):
        rc.core_seconds([[3.0, 1, 1, 1.0, 0], [9.0, 1, 1, 1.0, 0]], 5.0)


def test_every_rule_against_a_run_is_checked_again(pilot):
    _, runs = pilot
    good = copy.deepcopy(runs[0]["keda"].raw)
    assert rc.objections(good) == []
    planner = copy.deepcopy(runs[0]["joint"].raw)
    planner["planner"]["decisions"] = [{**d, "t": d["t"] + 20.0} for d in planner["planner"]["decisions"]][:-1]
    assert rc.objections(planner) == []
    changes = {"k6": {**good, "k6_job": "Failed"},
               "requests": {**good, "load": {**good["load"], "requests": int(good["planned"] * 0.98)}},
               "looks": {**good, "readings": [r for r in good["readings"] if not 500 < r[0] < 540]},
               "restarted": {**planner, "helper_restarts": 1},
               "missed": {**planner, "planner": {"errors": 0, "decisions": planner["planner"]["decisions"][:-3]}},
               "read": {**planner, "planner": {**planner["planner"], "errors": 3}},
               "late": {**good, "controllers_s": 95.0},
               "early": {**good, "controllers_s": 20.0}}
    for word, run in changes.items():
        assert any(word in x for x in rc.objections(run)), (word, rc.objections(run))


def test_a_machine_that_the_protocol_refuses_is_named(pilot):
    machine = rc.read_json(H11 / "pilot" / "runs" / "0" / "machine.json.gz")
    assert rc.odd_machines(H11 / "pilot" / "runs", pilot[1]) == []
    other = {**machine, "processor": {**machine["processor"], "Model name": "Neoverse-V3"}}
    slow = {**machine, "sha256_mb_s": {"alone": 1900.0}}
    small = {**machine, "node": {**machine["node"], "node_cpu": 3.1}}
    assert [len(rc.machine_objections(m)) for m in (machine, other, slow, small)] == [0, 1, 1, 1]


# --- the pilot, counted again ----------------------------------------------------------------------------------------

def test_the_pilot_s_runs_cost_what_their_records_say(pilot):
    _, runs = pilot
    assert len(runs) == 18 and all(set(arms) == set(rc.ARMS) for arms in runs.values())
    every = [r for arms in runs.values() for r in arms.values()]
    assert max(abs(r.j - r.raw["J"]) / r.raw["J"] for r in every) < 5e-4      # the record's times: a tenth of a second
    assert all(r.late == r.raw["late"] for r in every)


def test_the_pilot_s_claims_come_out_as_the_scorer_wrote_them(pilot):
    _, runs = pilot
    report = (H11 / "pilot" / "PILOT.md").read_text(encoding="utf-8")
    counted = rc.claims(runs)
    assert rc.differences(counted, report) == []
    wrong = report.replace("+36.5%", "+36.9%").replace("| 0.00017 | yes |", "| 0.00017 | no |")
    assert [d.split(":")[0] for d in rc.differences(counted, wrong)] == ["H11a", "H11f"]


def test_the_pilot_s_twins_come_out_as_the_scorer_wrote_them(pilot):
    _, runs = pilot
    expected = rc.read_expected(H11 / "pilot" / "expected.csv")
    found = rc.twins(runs, expected, draws=1000)
    holds, forgets = found["holds"], found["forgets"]
    assert (round(holds["rank"], 3), round(forgets["rank"], 3)) == (0.936, 0.654)
    assert (round(100 * holds["error"], 1), round(100 * forgets["error"], 1)) == (6.9, 14.4)
    assert holds["rank_interval"] == pytest.approx((0.878, 0.959), abs=0.02)
    assert found["less"]["error_interval"] == pytest.approx((-0.117, -0.029), abs=0.02)
    assert found["H11i"] is True and found["H11j"] is True


def test_the_schedules_must_be_the_planned_ones(pilot):
    plan, runs = pilot
    assert rc.unplanned(plan, runs) == []
    other = copy.deepcopy(plan)
    other["schedules"][3]["seed"] += 1
    other["schedules"][5]["order"] = list(reversed(other["schedules"][5]["order"]))
    assert [x.split(":")[0] for x in rc.unplanned(other, runs)] == ["schedule 3", "schedule 5"]
