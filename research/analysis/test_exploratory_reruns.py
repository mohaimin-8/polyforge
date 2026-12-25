"""The exploratory re-runs: same cells, same seeds, one change each, nothing left behind."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analysis_exploratory_reruns as record  # noqa: E402
import exploratory_reruns as reruns  # noqa: E402

SMALL_AI = {"workload": "ai_cacheable", "tenant_mix": "uniform", "cluster_size": "small", "rep": 0}


def job_for(part: str, arm: str, **cell) -> reruns.Job:
    wanted = {**SMALL_AI, **cell}
    found = [j for j in reruns.jobs((part,)) if j.arm == arm
             and all(getattr(j.run, k) == v for k, v in wanted.items())]
    assert len(found) == 1, f"{part}/{arm}: {len(found)} jobs for {wanted}"
    return found[0]


def test_every_part_keeps_the_registered_seeds():
    registered = pd.concat([pd.read_csv(record.RESULTS / name) for name in
                            ("metrics_matrix_jointness.csv.gz", "metrics_matrix_heldout.csv.gz")])
    seeds = {(r.workload, r.tenant_mix, r.cluster_size, r.rep): r.seed
             for r in registered.itertuples()}
    for job in reruns.jobs(reruns.PARTS):
        r = job.run
        assert r.seed == seeds[(r.workload, r.tenant_mix, r.cluster_size, r.rep)]


def test_a_registered_arm_replays_its_export_bit_for_bit():
    row = reruns.measure(job_for("usage", "layered_small_tuned"))
    ref = pd.read_csv(record.RESULTS / "metrics_matrix_jointness.csv.gz", float_precision="round_trip")
    ref = ref[(ref.system == "layered_small_tuned")]
    for key, value in SMALL_AI.items():
        ref = ref[ref[key] == value]
    for metric in reruns.METRICS:
        assert row[metric] == ref.iloc[0][metric], metric


def test_the_registered_stack_breaks_the_replica_cap_and_the_capped_one_never_does():
    loose = reruns.measure(job_for("usage", "layered_small_tuned"))
    held = reruns.measure(job_for("caps", "layered_small_tuned_capped"))
    assert loose["replica_cap_broken"] == loose["steps"]
    assert held["replica_cap_broken"] == 0
    assert held["cache_cap_broken"] == 0


def test_the_scores_fairness_weight_is_the_planners_for_eight_tenants():
    """The planner sums cost and violation over the tenants and adds fairness
    once; the score averages all three. Eight times the score is therefore the
    planner's sum with eight times the planner's fairness weight."""
    weights = reruns.Weights()
    costs, violations, jain = [0.01, 0.03] * 4, [0.0, 0.2] * 4, 0.9
    score = (weights.alpha * sum(costs) / 8 / 0.01 + weights.beta * sum(violations) / 8
             + weights.gamma * (1 - jain))
    planner = (weights.alpha * sum(costs) / 0.01 + weights.beta * sum(violations)
               + reruns.SCORE_GAMMA * (1 - jain))
    assert planner == pytest.approx(8 * score)


def test_the_new_planner_arms_differ_from_the_registered_ones_only_in_what_they_say():
    arms = reruns.extra_arms()
    for search in ("jcac_converged", "jcac_decoupled"):
        registered = reruns.SYSTEMS[search]
        weighted, scored = arms[f"{search}_score_gamma"][0], arms[f"{search}_score_terms"][0]
        assert weighted.params == registered.params
        assert scored.params == {**registered.params, "objective_term": "violation"}
        assert weighted.gamma == scored.gamma == reruns.SCORE_GAMMA
        assert registered.gamma is None


def test_a_refused_chat_request_takes_the_work_of_a_crud_read():
    try:
        reruns.sim_backend._apply_model_form(reruns.REFUSED_WORK)
        chat = reruns.model.Demand(rps={"chat": 10.0})
        read = reruns.model.Demand(rps={"crud_read": 10.0})
        assert chat.work_units(0, "none") == pytest.approx(read.work_units(0, "none"))
        assert chat.work_units(0, "small") == pytest.approx(200.0)
    finally:
        reruns.sim_backend._apply_model_form(())
    assert reruns.model.Demand(rps={"chat": 10.0}).work_units(0, "none") == pytest.approx(200.0)


def test_a_partial_rerun_replaces_its_own_parts_and_keeps_the_others(tmp_path):
    old = pd.DataFrame({"part": ["usage", "caps", "caps"], "system": ["a", "b", "c"], "x": [1 / 3, 0.1 + 0.2, 2.0]})
    path = tmp_path / "runs.csv.gz"
    reruns.write_csv(old, path)
    fresh = pd.DataFrame({"part": ["caps"], "system": ["d"], "x": [5.0]})
    merged = reruns.with_kept_parts(fresh, ("caps",), path)
    assert merged[merged.part == "usage"].x.tolist() == [1 / 3]
    assert merged[merged.part == "caps"].system.tolist() == ["d"]
    assert reruns.with_kept_parts(fresh, reruns.PARTS, path) is fresh


def test_the_comparators_never_refuse_so_their_registered_runs_stand():
    main = record._read("metrics_matrix_jointness.csv.gz")
    record.check_never_refuse(main, record.COMPARATORS)
    with pytest.raises(ValueError, match="jcac_converged"):
        record.check_never_refuse(main, (record.TREATMENT,))


def test_the_four_ways_to_count_a_refusal_differ_in_nothing_but_the_count():
    rows, main = record.load_reruns(), record._read("metrics_matrix_jointness.csv.gz")
    ways = record.refusal_counts(rows, main)
    assert tuple(ways) == record.REFUSAL_COUNTS
    cost = {way: record.points(frame, record.TREATMENT, "total_cost_usd") for way, frame in ways.items()}
    registered, registered_billed, light, light_billed = cost.values()
    assert all(len(c) == 60 and c.notna().all() for c in cost.values())
    pd.testing.assert_series_equal(registered, record.points(main, record.TREATMENT, "total_cost_usd"))
    for free, dear in ((registered, registered_billed), (light, light_billed)):
        without_ai = free.index.difference(record.with_ai(free).index)
        assert len(without_ai) == 24
        assert (dear >= free).all()
        pd.testing.assert_series_equal(dear[without_ai], free[without_ai])


def test_the_rerun_counts_the_refused_requests_as_the_registered_recount_does():
    rows = record.load_reruns()
    usage = record.with_shed_counts(rows[(rows.part == "usage") & (rows.system == record.TREATMENT)])
    served = record.served_and_billed()[0]
    pairs = usage.merge(served, on=record.KEYS, suffixes=("", "_registered"), validate="1:1")
    assert len(pairs) == 300
    assert pairs.shed.to_numpy() == pytest.approx(pairs.shed_registered.to_numpy())


def test_the_stack_held_to_the_caps_never_refuses_either():
    rows = record.load_reruns()
    assert rows[rows.part == "caps"].steps_none.sum() == 0


def test_a_run_leaves_no_extra_arm_and_no_patched_controller_behind():
    arms, controller = set(reruns.SYSTEMS), reruns.simulate.JCACController
    reruns.measure(job_for("caps", "layered_small_tuned_capped"))
    assert set(reruns.SYSTEMS) == arms
    assert reruns.simulate.JCACController is controller


def test_the_state_is_restored_when_a_run_raises(monkeypatch):
    arms, controller = set(reruns.SYSTEMS), reruns.simulate.JCACController

    def broken(run):
        raise RuntimeError("no run")

    monkeypatch.setattr(reruns.sim_backend, "execute", broken)
    with pytest.raises(RuntimeError, match="no run"):
        reruns.measure(job_for("caps", "layered_small_tuned_capped"))
    assert set(reruns.SYSTEMS) == arms
    assert reruns.simulate.JCACController is controller


def test_the_hold_fallback_returns_the_configuration_it_is_given():
    base = reruns.model.TenantState(replicas=4, cache_mb=256, tier="small")
    hold = object.__new__(reruns.HoldFallback)
    assert hold._clamped_shed("t00", base) is base


def test_replica_moves_count_each_tenant_on_its_own():
    rows = [{"step": s, "tenant": t, "replicas": n} for s, pair in
            enumerate([(1, 5), (3, 5), (2, 4), (2, 6)], 1) for t, n in zip("ab", pair)]
    assert reruns.replica_moves(rows) == (2, 2)


def test_billing_adds_the_price_of_each_shed_request_to_the_cost():
    frame = pd.DataFrame({"total_cost_usd": [2.0, 3.0], "shed": [1000.0, 0.0]})
    assert record.billed(frame, 1e-4).total_cost_usd.tolist() == pytest.approx([2.1, 3.0])
    assert frame.total_cost_usd.tolist() == [2.0, 3.0]


def test_the_bill_adds_up_and_a_run_without_ai_traffic_buys_no_model():
    row = reruns.measure(job_for("usage", "hpa_fair_capped", workload="crud_steady"))
    split = record.bill(pd.DataFrame([row])).iloc[0]
    assert split.model_usd == pytest.approx(0.0, abs=1e-12)
    assert split.replica_usd + split.cache_usd == pytest.approx(row["total_cost_usd"])


def test_cost_per_thousand_pools_requests_not_runs():
    runs = pd.DataFrame({"total_cost_usd": [1.0, 1.0], "served": [1000.0, 9000.0]})
    assert record.per_thousand(runs) == pytest.approx(0.2)


def test_every_shed_step_has_exactly_one_cause():
    rows = record.load_reruns()
    assert (rows.shed_forced + rows.shed_chosen == rows.steps_none).all()
    assert (rows.shed_forced_premium <= rows.shed_forced).all()
    assert (rows.shed_chosen_premium <= rows.shed_chosen).all()


def test_the_registered_runs_stand_in_only_where_the_fallback_never_fired():
    cell = {"tenant_mix": "uniform", "cluster_size": "small", "rep": 0, "system": record.FLOOR}
    main = pd.DataFrame([{**cell, "workload": "crud_steady", "plan_fallback_share": 0.0},
                         {**cell, "workload": "ai_cacheable", "plan_fallback_share": 0.4}])
    rows = pd.DataFrame([{**cell, "workload": "ai_cacheable", "part": "fallback", "system": reruns.HOLDING}])
    held = record.holding_everywhere(rows, main)
    assert sorted(held.workload) == ["ai_cacheable", "crud_steady"]
    assert set(held.system) == {reruns.HOLDING}
    fired = main.assign(plan_fallback_share=0.4)
    with pytest.raises(ValueError, match="without AI traffic"):
        record.holding_everywhere(rows, fired)


def test_the_affordable_rate_costs_exactly_the_budget():
    rate = record.affordable_chat_rps(5.0)
    config = reruns.model.TenantConfig("t00", hourly_budget_usd=5.0)
    state = reruns.model.TenantState(replicas=1, cache_mb=max(reruns.model.CACHE_LEVELS_MB), tier="small")
    step = reruns.model.evaluate_step(config, state, reruns.model.Demand(rps={"chat": rate}))
    budget = 5.0 * reruns.model.CONTROL_INTERVAL_S / 3600.0
    assert step.cost_tier_usd + step.cost_infra_usd == pytest.approx(budget)


def test_the_gate_names_a_registered_metric_that_moved():
    rows = record.load_reruns()
    assert record.gate(rows)[1] == 0
    moved = rows.copy()
    first = moved.index[moved.part == "usage"][0]
    moved.loc[first, "mean_violation"] += 1e-12
    assert record.gate(moved)[1] == 1


def test_the_committed_record_is_what_the_committed_runs_give():
    committed = (HERE / record.RECORD).read_text(encoding="utf-8")
    assert record.build(record.load_reruns()) == committed
