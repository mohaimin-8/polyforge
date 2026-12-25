"""The level field again, refused requests light: same cells, same seeds, one change."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analysis_exploratory_level as section  # noqa: E402
import exploratory_level as reruns  # noqa: E402

# the gate refuses here
CELL = {"workload": "ai_cacheable", "tenant_mix": "besteffort_heavy", "cluster_size": "small", "rep": 0}
GATED = "layered_small_level_gated"


def job_for(part: str, experiment: str, arm: str, **cell) -> reruns.Job:
    wanted = {**CELL, **cell, "system": arm}
    found = [j for j in reruns.jobs(experiment) if j.part == part
             and all(getattr(j.run, k) == v for k, v in wanted.items())]
    assert len(found) == 1, f"{part}/{experiment}/{arm}: {len(found)} jobs for {wanted}"
    return found[0]


@pytest.mark.parametrize("experiment", reruns.EXPERIMENTS)
def test_every_refusing_arm_is_run_again_on_its_registered_cells_and_seeds(experiment):
    registered = section.registered(experiment)
    refusing = registered[registered.system.isin(reruns.REFUSING)]
    again = {(j.run.system, *(getattr(j.run, k) for k in reruns.CELL_KEYS)): j.run.seed
             for j in reruns.jobs(experiment) if j.part == "refused"}
    assert again == {(r.system, *(getattr(r, k) for k in reruns.CELL_KEYS)): r.seed for r in refusing.itertuples()}


@pytest.mark.parametrize("experiment", reruns.EXPERIMENTS)
def test_an_arm_that_is_not_run_again_never_refused_a_request(experiment):
    registered = section.registered(experiment)
    refused = set(registered[registered.tier_none_step_share > 0].system)
    assert refused <= set(reruns.REFUSING)


def test_the_change_is_the_only_change():
    for experiment in reruns.EXPERIMENTS:
        before = {j.run.run_id: j.run for j in reruns.jobs(experiment) if j.part == "published"}
        after = {j.run.run_id: j.run for j in reruns.jobs(experiment) if j.part == "refused"}
        assert before and set(before) <= set(after)
        for run_id, run in before.items():
            changed = after[run_id]
            assert dict(changed.model_form) == {**dict(run.model_form), **dict(reruns.REFUSED_WORK)}
            assert (changed.economy, changed.transition_costs, changed.seed) == (
                run.economy, run.transition_costs, run.seed)


def test_the_late_replicas_the_agent_row_and_the_gpu_prices_stay_as_registered():
    assert job_for("refused", "matrix_level2_lag", GATED).run.transition_costs
    assert dict(job_for("refused", "matrix_level2_mono", GATED).run.model_form)["agent_latency_small"] == 937.5
    assert dict(job_for("refused", "matrix_level2_gpu", "layered_small_gpu_gated").run.economy)[
        "tier_cost_large"] == 1.518e-4


def test_an_unchanged_run_replays_its_export_bit_for_bit():
    row = reruns.measure(job_for("published", "matrix_level2", GATED))
    ref = section.registered("matrix_level2")
    ref = ref[ref.system == GATED]
    for key, value in CELL.items():
        ref = ref[ref[key] == value]
    assert ref.iloc[0].tier_none_step_share > 0
    for metric in reruns.METRICS:
        assert row[metric] == ref.iloc[0][metric], metric


def test_light_refusals_leave_the_gate_more_money_for_model_calls():
    """The gate refuses what the budget cannot pay for beside the replicas. With
    less refused work the replica layer keeps fewer of them, so it refuses less."""
    before = reruns.measure(job_for("published", "matrix_level2", GATED))
    after = reruns.measure(job_for("refused", "matrix_level2", GATED))
    assert after["tier_none_step_share"] < before["tier_none_step_share"]
    assert after["mean_violation"] < before["mean_violation"]


def test_a_rerun_of_one_experiment_keeps_the_others(tmp_path):
    path = tmp_path / "runs.csv.gz"
    old = pd.DataFrame({"experiment": ["a", "b"], "x": [1 / 3, 2.0]})
    reruns.write_csv(old, path)
    fresh = pd.DataFrame({"experiment": ["b"], "x": [5.0]})
    merged = reruns.with_kept(fresh, "b", path)
    assert merged[merged.experiment == "a"].x.tolist() == [1 / 3]
    assert merged[merged.experiment == "b"].x.tolist() == [5.0]
    assert reruns.with_kept(fresh, "b", tmp_path / "none.csv.gz") is fresh


def test_the_registered_verdicts_come_back_from_the_registered_runs():
    """This module's scorer against the three campaigns' own records."""
    passed = {name: [t.id for t in section.tests(section.registered, name) if t.passes]
              for name in section.CAMPAIGNS}
    assert passed == {"LEVEL": ["LV-T1"], "LEVEL_LAG": ["LL-H1", "LL-H2", "LL-H4", "LL-H5"],
                      "LEVEL2": ["L2-M1", "L2-G1", "L2-G3"]}


@pytest.mark.parametrize("experiment", section.PUBLISHED_RUNS)
def test_the_published_controller_is_compared_with_and_without_the_bill(experiment):
    effects = section.published_controller(section.registered, experiment)
    frame = section.prepared(section.registered, experiment)
    means = frame.groupby("system")[["J", "J_L"]].mean()
    assert {arm for arm, _ in effects} == {a for a in set(frame.system) if not a.startswith("jcac")} - {GATED}
    for (arm, score), (mean, low, high, share) in effects.items():
        gap = means.loc[section.PUBLISHED, score] - means.loc[arm, score]
        assert low < mean < high
        assert mean == pytest.approx(gap) and share == pytest.approx(gap / means.loc[arm, score])
    # the bill can only hurt the arm that refuses
    assert all(effects[(arm, "J_L")][0] > effects[(arm, "J")][0] for arm, _ in effects)


def test_on_ai_only_traffic_a_planner_cannot_react_to_the_lighter_load():
    """All of the trace's traffic is AI, and a refused request is 30 s late whatever load it leaves."""
    runs = section.load_runs()
    light = runs[(runs.experiment == "matrix_level2_trace") & (runs.part == "refused")]
    pairs = light.merge(section.registered("matrix_level2_trace"), on=section.level.KEYS, suffixes=("", "_before"))
    same = (pairs.total_cost_usd == pairs.total_cost_usd_before) & (pairs.mean_violation == pairs.mean_violation_before)
    unchanged = same.groupby(pairs.system).mean()
    assert unchanged.filter(like="jcac").tolist() == [1.0, 1.0]
    assert unchanged[GATED] < 1.0       # its replica rule reads the load


def test_the_ungated_tests_are_counted_by_stack():
    counted = section.ungated_tests({"LEVEL": (section.tests(section.registered, "LEVEL"),) * 2,
                                     "LEVEL2": (section.tests(section.registered, "LEVEL2"),) * 2})
    assert {arm: (n, before) for arm, (n, before, _) in counted.items()} == {
        "layered_small_level_capped": (6, 0), "layered_costaware_gpu_capped": (1, 0)}


def test_a_refusing_arm_without_new_runs_is_an_error():
    runs = pd.DataFrame({"experiment": ["matrix_level2"], "part": ["refused"], "system": ["jcac_level_ratchet"]})
    with pytest.raises(ValueError, match=GATED):
        section.changed(runs)("matrix_level2")
