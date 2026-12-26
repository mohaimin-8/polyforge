"""The best fixed plan on the plant with memory: WP1's line where nothing waits, and no arm's advantage."""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "comparators"), str(HERE.parent / "theory")]
import clairvoyant  # noqa: E402
import memory_fixed  # noqa: E402
import memory_plant  # noqa: E402
import model  # noqa: E402
import tune  # noqa: E402

STEPS = 12


@pytest.fixture(scope="module")
def one_run():
    args = tune.parse_args(["--plant", "B", "--mix", "own", "--budget", "enforced"])
    return dataclasses.replace(tune.build_runs(args, ["pop000"])["pop000"], steps=STEPS)


def with_load(run, load: float):
    form = {k: v / load if k == "replica_capacity_wu" else v for k, v in dict(run.model_form).items()}
    return dataclasses.replace(run, model_form=tuple(form.items()))


@pytest.fixture(scope="module")
def worlds(one_run):
    run = with_load(one_run, 16.0)
    return clairvoyant.world_for_run(run), memory_fixed.world_with_memory(run, 16.0)


def test_costs_and_shares_are_wp1s(worlds):
    registered, remembered = worlds
    assert (remembered.cap_replicas, remembered.cap_cache_mb, remembered.steps) == \
        (registered.cap_replicas, registered.cap_cache_mb, registered.steps)
    for a, b in zip(registered.tenants, remembered.tenants, strict=True):
        assert np.array_equal(a.cost, b.cost) and np.array_equal(a.shed, b.shed)


def test_every_state_inside_the_share_is_judged_with_memory_and_the_rest_never_chosen(worlds):
    registered, remembered = worlds
    n = len(registered.tenants)
    _, plan = clairvoyant.static_best(remembered, 0.0)
    for tenant, path in zip(remembered.tenants, plan, strict=True):
        r, c, _ = path[0]
        assert tenant.replicas[r] <= max(1, remembered.cap_replicas // n)
        assert tenant.cache_mb[c] <= remembered.cap_cache_mb // n
        outside = tenant.replicas > remembered.cap_replicas // n
        assert (tenant.violation[:, outside] == 1.0).all()
        assert (tenant.violation[:, 0] < 1.0).any()


def test_a_held_state_is_the_plants_own_line(one_run):
    run = with_load(one_run, 16.0)
    world = memory_fixed.world_with_memory(run, 16.0)
    from harness import sim_backend, workloads
    import simulate
    try:
        sim_backend._apply_economy(run.economy)
        sim_backend._apply_model_form(run.model_form)
        ids, buckets, configs, _ = workloads.build(run.workload, run.tenant_mix, run.cluster_size, run.seed, run.steps)
        demands = [b[ids[0]] for b in simulate.jitter_buckets(buckets, run.seed ^ sim_backend._JITTER_SALT)[1:]]
        plant = memory_plant.MemoryPlant(16.0)
        state = model.TenantState(1, model.CACHE_LEVELS_MB[0], "small")
        for demand in demands:
            plant.evaluate(configs[ids[0]], state, demand)
        late = plant.late_shares(plant.lines[ids[0]])
    finally:
        model.set_economy()
        model.set_model_form()
    assert np.allclose(world.tenants[0].violation[:, 0, 0, model.TIERS.index("small")], late)


def test_the_best_fixed_plan_is_no_worse_than_any_single_fixed_state(worlds):
    _, remembered = worlds
    best, _ = clairvoyant.static_best(remembered, 0.0)
    same = [[(0, 0, model.TIERS.index("small"))] * remembered.steps for _ in remembered.tenants]
    fairness = clairvoyant.FAIRNESS_WEIGHT                  # the choice is made tenant by tenant, without it
    assert best <= clairvoyant.plan_objective(remembered, same, 0.0) + fairness
