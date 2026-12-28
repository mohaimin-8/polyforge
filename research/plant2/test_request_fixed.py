"""The best fixed plan on the plant that follows every request: no state is missed, and arms meet the same requests."""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "comparators")]
import memory_fixed  # noqa: E402
import request_fixed as rf  # noqa: E402
import request_plant  # noqa: E402
import tune  # noqa: E402
from memory_fixed import clairvoyant, model, sim_backend, simulate, workloads  # noqa: E402

LOAD = 16.0


@pytest.fixture(scope="module")
def one_run():
    args = tune.parse_args(["--plant", "B", "--mix", "own", "--budget", "enforced"])
    run = dataclasses.replace(tune.build_runs(args, ["pop000"])["pop000"], steps=5)
    form = {k: v / LOAD if k == "replica_capacity_wu" else v for k, v in dict(run.model_form).items()}
    return dataclasses.replace(run, model_form=tuple(form.items()))


@pytest.fixture(scope="module")
def every_state(one_run):
    """H10's search with every state judged request by request: J, the states' late shares, and how many they are."""
    judged, by_steps = [], memory_fixed.held

    def held(config, state, demands, load):
        judged.append(state)
        return rf.held(config, state, demands,
                       request_plant.RequestPlant(load, one_run.seed ^ sim_backend._JITTER_SALT))
    memory_fixed.held = held
    try:
        world = memory_fixed.world_with_memory(one_run, LOAD)
    finally:
        memory_fixed.held = by_steps
    return clairvoyant.static_best(world, rf.PRICE_OUT)[0], world, len(judged)


def test_it_is_the_best_of_all_the_states_that_h10_tries(one_run, every_state, monkeypatch):
    judged, by_requests = [], rf.held
    monkeypatch.setattr(rf, "held", lambda *of: judged.append(of[1]) or by_requests(*of))
    best, _, tried = every_state
    assert rf.best_fixed(one_run, LOAD) == best and 0 < len(judged) < tried / 20


def test_what_a_state_costs_does_not_depend_on_how_its_latency_is_computed(one_run):
    asked = {k: v for k, v in dict(one_run.model_form).items()}
    whole, quick = (clairvoyant.world_for_run(run) for run in (one_run, rf.without_percentiles(one_run)))
    assert asked["mixture_p95"] == 1 and dict(one_run.model_form) == asked
    for a, b in zip(whole.tenants, quick.tenants, strict=True):
        assert np.isfinite(a.cost).any() and np.array_equal(a.cost, b.cost) and np.array_equal(a.shed, b.shed)


def test_no_state_is_better_than_the_value_that_it_cannot_fall_below(one_run, every_state):
    _, world, _ = every_state
    seed, met = one_run.seed ^ sim_backend._JITTER_SALT, 0.0
    try:
        sim_backend._apply_economy(one_run.economy)
        sim_backend._apply_model_form(one_run.model_form)
        ids, buckets, configs, _ = workloads.build(one_run.workload, one_run.tenant_mix, one_run.cluster_size,
                                                   one_run.seed, one_run.steps)
        scored, plant = simulate.jitter_buckets(buckets, seed)[1:], request_plant.RequestPlant(LOAD, seed)
        for tid, tenant in zip(ids, world.tenants, strict=True):
            floor, late = rf.floors(tenant, configs[tid], [b[tid] for b in scored], plant), tenant.violation.sum(axis=0)
            assert (floor <= late + 1e-9).all() and (floor >= -1e-9).all()
            met = max(met, float((floor[late < 4] / np.maximum(late[late < 4], 1e-9)).max()))
    finally:
        model.set_economy()
        model.set_model_form()
    assert met > 0.5                            # and somewhere it says something


def test_with_the_same_servers_a_smaller_cache_leaves_no_fewer_late_but_for_the_slack(every_state):
    _, world, _ = every_state
    for tenant in world.tenants:
        late = tenant.violation.sum(axis=0)
        inside = late < tenant.violation.shape[0]               # outside the share every request counts as late
        for c in range(1, late.shape[1]):
            both = inside[:, c - 1] & inside[:, c]
            assert (late[:, c - 1][both] >= late[:, c][both] - rf.SLACK / 5).all()


def test_a_state_that_is_held_gets_what_an_arm_gets_that_never_moves(one_run):
    seed = one_run.seed ^ sim_backend._JITTER_SALT
    state = model.TenantState(replicas=2, cache_mb=model.CACHE_LEVELS_MB[-1], tier="mid")
    try:
        sim_backend._apply_economy(one_run.economy)
        sim_backend._apply_model_form(one_run.model_form)
        ids, buckets, configs, _ = workloads.build(one_run.workload, one_run.tenant_mix, one_run.cluster_size,
                                                   one_run.seed, one_run.steps)
        with request_plant.installed(LOAD):
            arm = simulate.run("static", ids, buckets, configs, controller_params={"fixed_replicas": 2},
                               jitter_seed=seed)
        scored = simulate.jitter_buckets(buckets, seed)[1:]
        late = [rf.held(configs[tid], state, [b[tid] for b in scored], request_plant.RequestPlant(LOAD, seed))
                for tid in ids]
    finally:
        model.set_economy()
        model.set_model_form()
    assert arm.mean_violation == pytest.approx(np.mean(late), abs=1e-12)


def test_it_comes_near_to_the_step_law_s_plan(one_run):
    assert abs(rf.best_fixed(one_run, LOAD) - memory_fixed.best_fixed(one_run, LOAD)) < 0.2
