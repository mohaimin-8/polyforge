"""The plant with memory: the laws WP11c tests, the registered plant at a light load, and what an overload leaves."""

from __future__ import annotations

import dataclasses
import math
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parent
sys.path[:0] = [str(HERE), str(RESEARCH / "comparators"), str(RESEARCH.parent / "testbed" / "validation")]
import memory_plant as mp  # noqa: E402
import arms  # noqa: E402
import model  # noqa: E402
import queue_sim as qs  # noqa: E402
import simulate  # noqa: E402
import tune  # noqa: E402

PREMIUM = model.TenantConfig("a", "premium")
ONE_SMALL = model.TenantState(replicas=1, cache_mb=0, tier="small")
CAPACITY = 38.51                 # requests per second of a full small replica


def form_of(load: float) -> dict:
    """Plant B's model form, whose capacity counts `load` real requests as one."""
    form, _ = tune.plant_bundle("B")
    return {k: v / load if k == "replica_capacity_wu" else v for k, v in dict(form).items()}


@pytest.fixture
def plant_b():
    """The run's model form in force, as sim_backend sets it before every run."""
    from harness import sim_backend

    def put(load: float = 1.0) -> mp.MemoryPlant:
        sim_backend._apply_economy(tuple(dict(tune.plant_bundle("B")[1]).items()))
        sim_backend._apply_model_form(tuple(form_of(load).items()))
        return mp.MemoryPlant(load)
    yield put
    model.set_economy()
    model.set_model_form()


def rps(rate: float) -> model.Demand:
    return model.Demand(rps={"chat": rate})


def late_of(plant: mp.MemoryPlant, rates, state=ONE_SMALL, config=PREMIUM) -> np.ndarray:
    for r in rates:
        plant.evaluate(config, state, rps(r))
    return plant.late_shares(plant.lines[config.tenant_id])


def test_a_lone_request_takes_l0_and_a_full_replica_serves_the_plants_capacity(plant_b):
    for tier, service in plant_b().services.items():
        assert service.time_s(1.0) == pytest.approx(model.tier_base_latency_ms("chat", tier) / 1000)
        assert service.rate(1e6, 3) == pytest.approx(3 * CAPACITY / model.WU_TIER_FACTOR[tier], rel=1e-3)
        assert 0.8 < service.theta < 1.0


def test_the_load_changes_what_a_request_stands_for_and_not_the_replica(plant_b):
    a, b = plant_b(1.0).services, plant_b(16.0).services
    assert all(a[t].l0_s == b[t].l0_s and a[t].theta == pytest.approx(b[t].theta) for t in a)


def test_at_a_light_load_the_two_plants_agree(plant_b):
    plant = plant_b()
    for tier in mp.SERVING:
        for slo_class in model.SLO_CLASS_FACTOR:
            config, state = model.TenantConfig(tier + slo_class, slo_class), dataclasses.replace(ONE_SMALL, tier=tier)
            demand = rps(0.02)
            for _ in range(5):
                plant.evaluate(config, state, demand)
            late = plant.late_shares(plant.lines[config.tenant_id])
            assert late == pytest.approx([model.evaluate_step(config, state, demand).violation] * 5, abs=0.03)


def test_an_overload_is_served_later_and_the_registered_plant_forgets_it(plant_b):
    plant = plant_b()
    rates = [0.5 * CAPACITY, 2.5 * CAPACITY, 0.5 * CAPACITY, 0.5 * CAPACITY, 0.1 * CAPACITY, 0.1 * CAPACITY,
             0.1 * CAPACITY]
    late = late_of(plant, rates)
    forgets = [model.evaluate_step(PREMIUM, ONE_SMALL, rps(r)).violation for r in rates]
    assert late[0] < 0.2 and late[2] > 0.99 and forgets[2] == forgets[0]
    assert late[-1] == pytest.approx(forgets[-1], abs=0.03)  # by then the pool has caught up
    line = plant.lines["a"]
    assert line.came[-1] == pytest.approx(sum(rates) * mp.STEP_S) and line.inside <= mp.EMPTY


def test_the_law_is_the_step_form_of_the_testbed_model(plant_b):
    plant = plant_b()
    counts = [100, 700, 500, 90, 40, 0, 300, 20]
    late = late_of(plant, [c / mp.STEP_S for c in counts], dataclasses.replace(ONE_SMALL, tier="mid"))
    mid = plant.services["mid"]
    sizes = tuple(np.exp(np.array([-1.0, 1.0]) * plant.sigma))
    tier = qs.Tier(mid.l0_s, mid.theta, 1, sizes)
    slices = qs.fluid({"mid": counts}, {"mid": 1}, qs.Plant({"mid": tier}, gamma=0.0, slots=mp.SLOTS))
    for k, n in enumerate(counts):
        own = [x for x in slices if mp.STEP_S * k <= x.t < mp.STEP_S * (k + 1)]
        within = sum(x.n * qs.lognormal_cdf(2.5 - x.wait_s, x.service_s, plant.sigma) for x in own)
        assert late[k] == pytest.approx(1 - within / n if n else 0.0, abs=1e-6)


def test_after_a_scale_down_a_newcomer_waits_for_the_replicas_that_are_left(plant_b):
    plant, many = plant_b(), dataclasses.replace(ONE_SMALL, replicas=10)
    plant.evaluate(PREMIUM, many, rps(9 * CAPACITY))             # ten replicas keep up, some hundred are in service
    plant.evaluate(PREMIUM, ONE_SMALL, rps(0.1 * CAPACITY))
    line, shrunk = plant.lines["a"], mp.PER_STEP
    late = plant.late_shares(line)                               # afterwards the line is known to its end
    ahead = line.came[shrunk] - line.left[shrunk]
    until_a_slot = (ahead - mp.SLOTS) / CAPACITY
    assert ahead > 5 * mp.SLOTS and until_a_slot > 5.0
    entry = mp.entries(line.came[:shrunk + 1], line.left, [mp.SLOTS * r for r in line.replicas])[-1]
    assert (entry - shrunk) * mp.DT_S == pytest.approx(until_a_slot, abs=1.0)
    assert late[0] < 0.6 and late[1] > 0.95


def test_who_comes_later_never_gets_a_slot_earlier():
    rng = np.random.default_rng(0)
    came, left, room = np.cumsum(rng.integers(0, 9, 60)), np.cumsum(rng.integers(0, 7, 60)), rng.integers(1, 5, 60) * 4
    got = mp.entries(came.tolist(), left.tolist(), room.tolist())
    slow = [next((j for j in range(s, 60) if came[s] - left[j] <= room[j]), 59) for s in range(60)]
    assert got.tolist() == slow and (np.diff(got) >= 0).all()


def test_a_refused_tenant_loses_its_new_requests_while_the_line_drains(plant_b):
    plant = plant_b()
    plant.evaluate(PREMIUM, ONE_SMALL, rps(3 * CAPACITY))
    waiting = plant.lines["a"].waiting
    refused = plant.evaluate(PREMIUM, dataclasses.replace(ONE_SMALL, tier="none"), rps(CAPACITY))
    line = plant.lines["a"]
    assert waiting > 500 and line.waiting < waiting - 300 and line.tiers[-1] == "small"
    assert refused.violation == 1.0 and refused.ai_shed_requests == pytest.approx(10 * CAPACITY)
    assert plant.late_shares(line)[1] == 1.0


def test_every_controller_sees_the_step_and_what_waits_as_one_demand(plant_b):
    plant = plant_b(16.0)
    state = model.TenantState(replicas=1, cache_mb=128, tier="small")
    asked = {"a": rps(0.3 * CAPACITY), "b": rps(0.01)}
    assert plant.seen(asked) == asked                        # nothing served yet, nothing waits
    for tid in asked:
        plant.evaluate(model.TenantConfig(tid), state, asked[tid])
    seen = plant.seen(asked)
    assert seen["b"] is asked["b"]
    extra = (seen["a"].work_units(128) - asked["a"].work_units(128)) * mp.STEP_S * 16.0
    assert extra == pytest.approx(plant.lines["a"].waiting) and extra > 0


def test_nobody_stays_longer_than_the_timeout(plant_b):
    plant = plant_b()
    late_of(plant, [5 * CAPACITY] * 20)
    line = plant.lines["a"]
    came, left = np.array(line.came), np.array(line.left)
    behind = round(mp.TIMEOUT_S / mp.DT_S)
    assert (left[behind:] >= came[:-behind] - 1e-6).all()


def test_only_chat_requests_are_served(plant_b):
    with pytest.raises(ValueError, match="agent"):
        plant_b().evaluate(PREMIUM, ONE_SMALL, model.Demand(rps={"agent": 1.0}))


@pytest.fixture
def one_run():
    args = tune.parse_args(["--plant", "B", "--mix", "own", "--budget", "enforced", "--steps", "30"])
    return tune.build_runs(args, ["pop000"])["pop000"]


def test_a_run_on_the_memory_plant_keeps_its_costs_and_leaves_nothing_behind(one_run):
    params = arms.sample_configs("rules", 1, 0)[0]
    before = (simulate.run, simulate.evaluate_step)
    registered = arms.execute("rules", params, one_run)["metrics"]
    with mp.installed():
        remembered = arms.execute("rules", params, one_run)["metrics"]
        again = arms.execute("rules", params, one_run)["metrics"]
    assert (simulate.run, simulate.evaluate_step) == before
    assert remembered == again == {**registered, **{k: remembered[k] for k in (
        "mean_violation", "mean_jain", "violation_step_share")}}
    assert remembered["mean_violation"] == pytest.approx(registered["mean_violation"], abs=0.05)
    assert not math.isclose(remembered["mean_violation"], registered["mean_violation"], abs_tol=1e-9)


def test_what_the_plant_does_not_model_is_refused(one_run):
    with mp.installed(), pytest.raises(ValueError, match="transition_costs"):
        arms.execute("rules", arms.sample_configs("rules", 1, 0)[0],
                     dataclasses.replace(one_run, transition_costs=True))
    assert simulate.evaluate_step is model.evaluate_step
