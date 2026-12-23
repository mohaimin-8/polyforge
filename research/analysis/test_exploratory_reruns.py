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
