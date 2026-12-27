"""The planners that remember: their model is the plant's own, and nothing else about WP9's planners changes."""

from __future__ import annotations

import copy
import dataclasses
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import memory_planner as planner  # noqa: E402
import memory_plant as mp  # noqa: E402
from memory_planner import arms, model  # noqa: E402
from test_memory_plant import ONE_SMALL, form_of, one_run, plant_b, rps  # noqa: E402,F401

BEFORE = {"nothing yet": [], "calm": [0.4, 0.2, 0.3], "a burst": [0.5, 9.0, 8.0], "a long overload": [6.0] * 14}
COMING = [2.0, 0.0, 6.0]
STATES = [model.TenantState(r, c, t) for r in (1, 2, 5) for c in (0, 128, 1024) for t in mp.SERVING]


@pytest.fixture
def registered(monkeypatch):
    """The planners beside WP9's arms, for one test."""
    monkeypatch.setattr(arms, "ARMS", dict(arms.ARMS))
    monkeypatch.setattr(arms, "FACTORIES", dict(arms.FACTORIES))
    planner.register()


def real(rates, load: float) -> list[float]:
    return [r * mp.STEP_S * load for r in rates]


@pytest.mark.parametrize("slo_class", sorted(model.SLO_CLASS_FACTOR))
@pytest.mark.parametrize("before", BEFORE.values(), ids=BEFORE)
def test_the_outlook_is_what_the_plant_does_if_the_state_is_held(plant_b, before, slo_class):
    plant, config = plant_b(16.0), model.TenantConfig("a", slo_class)
    for r in before:
        plant.evaluate(config, ONE_SMALL, rps(r))
    target_s = model.SLO_BASE_MS["ai"] * model.SLO_CLASS_FACTOR[slo_class] / 1000
    ahead = planner.outlook(plant, "a", STATES, real(COMING, 16.0), target_s)
    for i, state in enumerate(STATES):
        then = copy.deepcopy(plant)
        for r in COMING:
            then.evaluate(config, state, rps(r))
        assert ahead.late[:, i] == pytest.approx(then.late_shares(then.lines["a"])[len(before):], abs=1e-6), state


def test_a_candidate_is_judged_alike_alone_and_among_others(plant_b):
    plant = plant_b(16.0)
    for r in BEFORE["a burst"]:
        plant.evaluate(model.TenantConfig("a", "premium"), ONE_SMALL, rps(r))
    together = planner.outlook(plant, "a", STATES, real(COMING, 16.0), 2.5)
    for i, state in enumerate(STATES):
        alone = planner.outlook(plant, "a", [state], real(COMING, 16.0), 2.5)
        assert alone.late[:, 0] == pytest.approx(together.late[:, i], abs=1e-12)
        assert alone.p95_s[:, 0] == pytest.approx(together.p95_s[:, i], rel=1e-12)


def test_what_waits_makes_the_requests_behind_it_late(plant_b):
    plant = plant_b(16.0)
    clear = planner.outlook(plant, "a", STATES, real([0.2], 16.0), 2.5)
    for r in BEFORE["a long overload"]:
        plant.evaluate(model.TenantConfig("a", "premium"), ONE_SMALL, rps(r))
    behind = planner.outlook(plant, "a", STATES, real([0.2], 16.0), 2.5)
    first = STATES.index(ONE_SMALL)
    assert behind.late[0, first] == pytest.approx(1.0) and clear.late[0, first] < 0.5
    assert (behind.p95_s >= clear.p95_s - 1e-9).all()


@pytest.mark.parametrize("speed", planner.BELIEFS)
def test_a_wrong_belief_is_the_outlook_of_a_plant_with_servers_of_that_speed(plant_b, speed):
    plant = plant_b(16.0)
    for r in BEFORE["a burst"]:
        plant.evaluate(model.TenantConfig("a", "premium"), ONE_SMALL, rps(r))
    other = copy.deepcopy(plant)
    other.services = planner.believed(plant.services, speed)
    asked = STATES, real(COMING, 16.0), 2.5
    ours = planner.outlook(plant, "a", *asked, other.services)
    theirs, right = planner.outlook(other, "a", *asked), planner.outlook(plant, "a", *asked)
    assert (ours.late == theirs.late).all() and (ours.p95_s == theirs.p95_s).all()
    worse, better = (ours, right) if speed < 1.0 else (right, ours)
    assert (worse.late >= better.late - 1e-9).all() and worse.late.sum() > better.late.sum()


def test_servers_that_never_finish_are_refused(plant_b):
    with pytest.raises(ValueError, match="0 times as fast"):
        planner.believed(plant_b().services, 0)


def test_at_a_light_load_the_percentile_is_the_registered_plants(plant_b):
    plant, config = plant_b(), model.TenantConfig("a", "standard")
    ahead = planner.outlook(plant, "a", STATES, real([0.01], 1.0), 6.25)
    for i, state in enumerate(STATES):
        registered = model.evaluate_step(config, state, rps(0.01)).ai_p95_ms / 1000
        assert ahead.p95_s[0, i] == pytest.approx(registered, rel=0.01), state


def test_a_step_without_requests_is_never_late(plant_b):
    ahead = planner.outlook(plant_b(), "a", STATES, [0.0, 0.0], 2.5)
    assert (ahead.late == 0.0).all() and (ahead.p95_s == 0.0).all()


def test_the_table_of_chances_is_the_plants_formula():
    wait, service = np.linspace(0.0, 7.0, 40), np.linspace(1.2, 9.0, 40)
    assert planner.on_time(6.25, wait, service, 0.4) == pytest.approx(
        mp.on_time(np.full(40, 6.25), wait, service, 0.4), abs=1e-7)


def test_the_arms_are_wp9s_but_for_their_model(registered):
    for name, base in planner.ARMS.items():
        ours, wp9 = arms.arm(name), arms.arm(base)
        assert dataclasses.replace(ours, name=wp9.name, controller=wp9.controller, maps_to=wp9.maps_to,
                                   description=wp9.description) == wp9
        assert arms.space(name) == arms.space(base)
        for speed in planner.BELIEFS:
            mistaken = arms.arm(planner.believing(name, speed))
            assert mistaken.fixed == (*ours.fixed, ("believed_speed", speed)) and mistaken.space == ours.space


def test_a_run_with_each_of_them_repeats_and_leaves_nothing_behind(registered, one_run):
    loaded = dataclasses.replace(one_run, model_form=tuple(form_of(16.0).items()))
    for name, base in planner.ARMS.items():
        params = arms.sample_configs(base, 1, 0)[0]
        with mp.installed(16.0):
            first, again, wp9 = (arms.execute(a, params, loaded)["metrics"] for a in (name, name, base))
        assert first == again and 0.0 <= first["mean_violation"] <= 1.0
        assert first["mean_violation"] != wp9["mean_violation"]
        assert mp.MemoryPlant.running is None


def test_a_belief_changes_a_run_and_the_right_one_does_not(registered, one_run):
    loaded = dataclasses.replace(one_run, model_form=tuple(form_of(16.0).items()))
    params, ours = arms.sample_configs("joint", 1, 0)[0], arms.arm("joint_memory")
    arms.ARMS["believes it right"] = dataclasses.replace(ours, fixed=(*ours.fixed, ("believed_speed", 1.0)))
    with mp.installed(16.0):
        plain, right, wrong = (arms.execute(name, params, loaded)["metrics"]
                               for name in ("joint_memory", "believes it right", "joint_memory@0.5"))
    assert plain == right and wrong != plain


def test_looking_at_the_decisions_does_not_change_them(registered, one_run):
    loaded = dataclasses.replace(one_run, model_form=tuple(form_of(16.0).items()))
    params = arms.sample_configs("joint", 1, 0)[0]
    with mp.installed(16.0):
        plain = arms.execute("joint_memory", params, loaded)["metrics"]
        with planner.logged() as log:
            seen = arms.execute("joint_memory", params, loaded)["metrics"]
    assert plain == seen and planner.RememberingPlanner.log is None
    assert len(log) % len({row["tenant"] for row in log}) == 0 and log[0]["n_points"] > 1
    inside = [row for row in log if row["theorem1_applies"]]
    assert inside and all(-1e-9 <= row["loss"] <= row["index"] + 1e-9 for row in inside)


def test_they_run_on_the_plant_with_memory_only(registered, one_run):
    with pytest.raises(RuntimeError, match="plant with memory"):
        arms.execute("joint_memory", arms.sample_configs("joint", 1, 0)[0], one_run)


def test_what_their_model_cannot_price_is_refused(plant_b, monkeypatch):
    monkeypatch.setattr(mp.MemoryPlant, "running", plant_b())
    with pytest.raises(ValueError, match="quality_weight"):
        planner.RememberingPlanner({"a": model.TenantConfig("a", "premium")}, quality_weight=1.0)
