"""Planners that differ in their law and in their sight of the queue: nothing else about WP9's and H10's changes."""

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
LOAD, HEAVY, STEPS = 16.0, 64.0, 15
STATES = [model.TenantState(r, c, t) for r in (1, 3) for c in (0, 128) for t in (*mp.SERVING, "none")]
AHEAD = [rps(3.0), rps(6.0), rps(0.5)]


@pytest.fixture
def registered(monkeypatch):
    """The planners beside WP9's arms, for one test."""
    monkeypatch.setattr(arms, "ARMS", dict(arms.ARMS))
    monkeypatch.setattr(arms, "FACTORIES", dict(arms.FACTORIES))
    memory_planner.register()
    sight.register()


@pytest.fixture
def crowded(one_run):  # noqa: F811
    """A short run with so many requests that a queue builds up."""
    return dataclasses.replace(one_run, steps=STEPS, model_form=tuple(form_of(HEAVY).items()))


@pytest.fixture
def behind(plant_b, monkeypatch):  # noqa: F811
    """A plant on which tenant a has a queue and tenant b has none, both asking for the same now."""
    plant = plant_b(LOAD)
    for _ in range(8):
        plant.evaluate(CONFIGS["a"], ONE_SMALL, rps(9.0))
        plant.evaluate(CONFIGS["b"], ONE_SMALL, rps(0.1))
    assert plant.lines["a"].waiting > 0.0 == plant.lines["b"].waiting
    monkeypatch.setattr(mp.MemoryPlant, "running", plant)
    return plant


def ahead_of(way: str, method: str, plant: mp.MemoryPlant) -> tuple[sight.SightPlanner, dict]:
    """The planner after one plan, and the forecasts that it judged its candidates by."""
    ours, seen = sight.SightPlanner(CONFIGS, sight=way, horizon_steps=4, forecast_method=method), {}
    judge = ours._project

    def noted(tid, state, horizon, *args, **kwargs):
        seen.setdefault(tid, [d.rps["chat"] for d in horizon])
        return judge(tid, state, horizon, *args, **kwargs)
    ours._project = noted
    ours.plan({tid: ONE_SMALL for tid in CONFIGS}, plant.seen({tid: rps(0.5) for tid in CONFIGS}))
    return ours, seen


@pytest.mark.parametrize("method", ("persistence", "holt"))
def test_a_planner_that_is_not_told_plans_on_the_steps_demand_and_one_that_is_told_on_the_queue_too(behind, method):
    told = behind.seen({"a": rps(0.5)})["a"].rps["chat"]
    for way, first in (("unseen", 0.5), ("told", told)):
        ours, seen = ahead_of(way, method, behind)
        assert seen["a"][0] == pytest.approx(first) and seen["b"] == pytest.approx([0.5] * 4)
        assert [d.rps["chat"] for d in ours.forecasts["a"].history] == [pytest.approx(first)]
    assert told > 1.0


def judged(way: str, horizon: list, headroom: float = 1.0) -> list[sight.Judged]:
    made = (memory_planner.RememberingPlanner(CONFIGS) if way == "memory"
            else sight.LawPlanner(CONFIGS, sight=way, headroom=headroom))
    plant = made.lines_of
    out = made._judge("a", STATES, horizon)
    assert made.lines_of is plant
    return out


def test_with_the_plants_law_and_no_sight_of_the_queue_the_steps_ahead_are_those_of_an_empty_plant(behind, monkeypatch):
    seen, unseen = judged("sees", AHEAD), judged("ahead", AHEAD)
    assert seen == judged("memory", AHEAD)
    monkeypatch.setattr(mp.MemoryPlant, "running", mp.MemoryPlant(LOAD))
    assert unseen == judged("memory", AHEAD) != seen


def test_a_planner_that_forgets_judges_every_step_ahead_by_itself(behind):
    alone, fresh, ahead = [judged("ahead", [d]) for d in AHEAD], judged("fresh", AHEAD), judged("ahead", AHEAD)
    for state, *steps in zip(fresh, *alone):
        assert state == pytest.approx([sum(x) / len(AHEAD) for x in zip(*steps)], abs=1e-9)
    small = STATES.index(ONE_SMALL)
    assert fresh[small][1] < ahead[small][1], "what the second step leaves behind does not reach the third"
    assert [x[0] for x in fresh] == pytest.approx([x[0] for x in ahead]), "the money is the same"


@pytest.mark.parametrize("way", [w for ways in sight.SIGHTS.values() for w in ways])
def test_a_headroom_makes_the_requests_more_and_not_the_money(behind, way):
    def of(headroom: float, horizon: list) -> list[sight.Judged]:
        if way in sight.SIGHTS["wp9_law_planner"]:
            return judged(way, horizon, headroom)
        ours = sight.SightPlanner(CONFIGS, sight=way, headroom=headroom)
        return [ours._project("a", s, horizon) for s in STATES]
    with_it, plain, more = of(1.5, AHEAD), of(1.0, AHEAD), of(1.0, sight.times(AHEAD, 1.5))
    assert [x[0] for x in with_it] == pytest.approx([x[0] for x in plain])
    assert [x[1:] for x in with_it] == [x[1:] for x in more] != [x[1:] for x in plain]


def test_the_arms_are_wp9s_joint_search_but_for_what_they_see_and_their_headroom(registered):
    wp9 = arms.arm("joint")
    assert sight.ARMS == ("joint_unseen", "joint_told", "joint_fresh", "joint_ahead", "joint_sees")
    for name in sight.ARMS:
        ours = arms.arm(name)
        assert ours.fixed == (*wp9.fixed, ("sight", name.removeprefix("joint_")))
        assert arms.space(name) == (*arms.space("joint"), sight.HEADROOM)
        assert dataclasses.replace(ours, name=wp9.name, controller=wp9.controller, maps_to=wp9.maps_to,
                                   description=wp9.description, fixed=wp9.fixed, space=wp9.space) == wp9


def test_without_a_headroom_two_of_them_are_h10s_and_where_a_queue_builds_up_all_five_differ(registered, crowded):
    params = arms.sample_configs("joint", 1, 0)[0]
    with mp.installed(HEAVY):
        h10 = {a: arms.execute(a, params, crowded)["metrics"] for a in ("joint", "joint_memory")}
        runs = {a: arms.execute(a, {**params, "headroom": 1.0}, crowded)["metrics"] for a in sight.ARMS}
        again = arms.execute("joint_fresh", {**params, "headroom": 2.0}, crowded)["metrics"]
    assert runs["joint_told"] == h10["joint"] and runs["joint_sees"] == h10["joint_memory"]
    late = {a: m["mean_violation"] for a, m in runs.items()}
    assert len(set(late.values())) == 5, late
    assert again["mean_violation"] != late["joint_fresh"] and mp.MemoryPlant.running is None


def test_they_run_on_a_plant_with_memory_only(registered, crowded):
    for arm in ("joint_unseen", "joint_fresh"):
        with pytest.raises(RuntimeError, match="plant with memory"):
            arms.execute(arm, arms.sample_configs(arm, 1, 0)[0], crowded)


def test_an_unknown_way_and_a_headroom_that_leaves_nothing_are_refused(behind):
    for made, way in ((sight.SightPlanner, "fresh"), (sight.LawPlanner, "told")):
        with pytest.raises(ValueError, match=way):
            made(CONFIGS, sight=way)
    with pytest.raises(ValueError, match="headroom"):
        sight.LawPlanner(CONFIGS, sight="sees", headroom=0.0)
