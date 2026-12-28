"""Planners that treat the queue differently: nothing else about WP9's and H10's planners changes."""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import memory_planner  # noqa: E402
import memory_plant as mp  # noqa: E402
import queue_sight as sight  # noqa: E402
from queue_sight import arms, model  # noqa: E402
from test_memory_plant import ONE_SMALL, form_of, one_run, plant_b, rps  # noqa: E402,F401

CONFIGS = {"a": model.TenantConfig("a", "premium"), "b": model.TenantConfig("b", "standard")}
METHODS = ("persistence", "holt")
LOAD, HEAVY = 16.0, 64.0
STEPS = 12


@pytest.fixture
def registered(monkeypatch):
    """The planners beside WP9's arms, for one test."""
    monkeypatch.setattr(arms, "ARMS", dict(arms.ARMS))
    monkeypatch.setattr(arms, "FACTORIES", dict(arms.FACTORIES))
    memory_planner.register()
    sight.register()


@pytest.fixture
def short_run(one_run):  # noqa: F811
    return dataclasses.replace(one_run, steps=STEPS)


@pytest.fixture
def crowded(short_run):
    """The same run with so many requests that a queue builds up."""
    return dataclasses.replace(short_run, model_form=tuple(form_of(HEAVY).items()))


@pytest.fixture
def behind(plant_b, monkeypatch):
    """A plant on which tenant a has a queue and tenant b has none, both asking for the same now."""
    plant = plant_b(LOAD)
    for _ in range(8):
        plant.evaluate(CONFIGS["a"], ONE_SMALL, rps(9.0))
        plant.evaluate(CONFIGS["b"], ONE_SMALL, rps(0.1))
    assert plant.lines["a"].waiting > 0.0 == plant.lines["b"].waiting
    monkeypatch.setattr(mp.MemoryPlant, "running", plant)
    return plant


def planner(way: str, method: str) -> sight.SightPlanner:
    return sight.SightPlanner(CONFIGS, sight=way, horizon_steps=4, forecast_method=method)


def ahead_of(way: str, method: str, plant: mp.MemoryPlant) -> tuple[sight.SightPlanner, dict]:
    """The planner after one plan, and the forecasts that it judged its candidates by."""
    ours, seen = planner(way, method), {}
    judge = ours._project

    def noted(tid, state, horizon, *args, **kwargs):
        seen.setdefault(tid, [d.rps["chat"] for d in horizon])
        return judge(tid, state, horizon, *args, **kwargs)
    ours._project = noted
    ours.plan({tid: ONE_SMALL for tid in CONFIGS}, plant.seen({tid: rps(0.5) for tid in CONFIGS}))
    return ours, seen


@pytest.mark.parametrize("method", METHODS)
def test_a_planner_that_is_not_told_plans_on_the_steps_demand(behind, method):
    ours, seen = ahead_of("unseen", method, behind)
    assert seen == {"a": pytest.approx([0.5] * 4), "b": pytest.approx([0.5] * 4)}
    assert [d.rps["chat"] for d in ours.forecasts["a"].history] == [0.5]


@pytest.mark.parametrize("method", METHODS)
def test_a_planner_that_counts_once_has_the_queue_in_the_first_step_only(behind, method):
    told = behind.seen({"a": rps(0.5)})["a"].rps["chat"]
    ours, seen = ahead_of("once", method, behind)
    assert told > 1.0
    assert seen["a"] == pytest.approx([told, 0.5, 0.5, 0.5]) and seen["b"] == pytest.approx([0.5] * 4)
    assert [d.rps["chat"] for d in ours.forecasts["a"].history] == [0.5], "the forecaster takes the queue for demand"


def test_the_queue_is_counted_anew_in_every_step(behind):
    ours, _ = ahead_of("once", "persistence", behind)
    behind.lines["a"].came.append(behind.lines["a"].came[-1])
    behind.lines["a"].left.append(behind.lines["a"].came[-1])       # everybody has been served
    ours.plan({tid: ONE_SMALL for tid in CONFIGS}, behind.seen({tid: rps(0.5) for tid in CONFIGS}))
    assert [d.rps["chat"] for d in ours.forecasts["a"].horizon()] == pytest.approx([0.5] * 4)


STATES = [model.TenantState(r, c, t) for r in (1, 3) for c in (0, 128) for t in (*mp.SERVING, "none")]
AHEAD = [rps(3.0), rps(6.0), rps(0.5)]


def judged(way: str, plant: mp.MemoryPlant, horizon: list) -> list[tuple[float, float, float]]:
    made = sight.LawPlanner(CONFIGS, sight=way) if way != "memory" else memory_planner.RememberingPlanner(CONFIGS)
    out = made._judge("a", STATES, horizon)
    assert made.lines_of is plant
    return out


def test_with_the_plants_law_and_no_sight_of_the_queue_the_steps_ahead_are_those_of_an_empty_plant(behind, monkeypatch):
    seen, unseen = judged("memory", behind, AHEAD), judged("ahead", behind, AHEAD)
    empty = mp.MemoryPlant(LOAD)
    monkeypatch.setattr(mp.MemoryPlant, "running", empty)
    assert unseen == judged("memory", empty, AHEAD) != seen


def test_a_planner_that_forgets_judges_every_step_ahead_by_itself(behind):
    alone = [judged("ahead", behind, [d]) for d in AHEAD]
    fresh = judged("fresh", behind, AHEAD)
    for state, *steps in zip(fresh, *alone):
        assert state == pytest.approx([sum(x) / len(AHEAD) for x in zip(*steps)], abs=1e-9)
    ahead = judged("ahead", behind, AHEAD)
    small = STATES.index(ONE_SMALL)
    assert fresh[small][1] < ahead[small][1], "what the second step leaves behind does not reach the third"
    assert [x[0] for x in fresh] == pytest.approx([x[0] for x in ahead]), "the money is the same"


def test_the_arms_are_wp9s_but_for_what_they_see(registered):
    assert set(sight.ARMS) == {f"{b}_{w}" for b in ("joint", "per_knob", "one_knob")
                               for w in ("unseen", "once", "fresh", "ahead")}
    for name, base in sight.ARMS.items():
        ours, wp9 = arms.arm(name), arms.arm(base)
        assert ours.fixed == (*wp9.fixed, ("sight", name.removeprefix(f"{base}_")))
        assert dataclasses.replace(ours, name=wp9.name, controller=wp9.controller, maps_to=wp9.maps_to,
                                   description=wp9.description, fixed=wp9.fixed) == wp9
        assert arms.space(name) == arms.space(base)


def test_where_nothing_waits_all_of_them_do_what_wp9s_planner_does(registered, short_run):
    params = arms.sample_configs("joint", 1, 0)[0]
    with mp.installed():
        wp9, unseen, once = (arms.execute(a, params, short_run)["metrics"]
                             for a in ("joint", "joint_unseen", "joint_once"))
    assert wp9 == unseen == once


def test_where_a_queue_builds_up_a_run_repeats_and_the_three_differ(registered, crowded):
    params = arms.sample_configs("joint", 1, 0)[0]
    with mp.installed(HEAVY):
        runs = {a: arms.execute(a, params, crowded)["metrics"] for a in ("joint", "joint_unseen", "joint_once")}
        assert runs["joint_once"] == arms.execute("joint_once", params, crowded)["metrics"]
    assert len({m["mean_violation"] for m in runs.values()}) == 3 and mp.MemoryPlant.running is None


def test_with_the_plants_law_the_three_differ_only_where_a_queue_builds_up(registered, short_run, crowded):
    params, three = arms.sample_configs("joint", 1, 0)[0], ("joint_memory", "joint_ahead", "joint_fresh")
    with mp.installed():
        light = [arms.execute(a, params, short_run)["metrics"] for a in three]
    with mp.installed(HEAVY):
        late = {arms.execute(a, params, crowded)["metrics"]["mean_violation"] for a in three}
    assert light[0] == light[1] == light[2] and len(late) == 3


@pytest.mark.parametrize("arm", ["joint_once", "joint_fresh"])
def test_they_run_on_a_plant_with_memory_only(registered, short_run, arm):
    with pytest.raises(RuntimeError, match="plant with memory"):
        arms.execute(arm, arms.sample_configs("joint", 1, 0)[0], short_run)


def test_an_unknown_way_is_refused(behind):
    for made, way in ((sight.SightPlanner, "fresh"), (sight.LawPlanner, "once")):
        with pytest.raises(ValueError, match=way):
            made(CONFIGS, sight=way)
