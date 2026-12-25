"""Section 19 of EXPLORATORY_RERUNS.md: how the counts behind it are made."""

from __future__ import annotations

import sys
from collections import Counter
from dataclasses import replace
from itertools import product
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis_exploratory_refusals as why  # noqa: E402
import exploratory_refusals as reruns  # noqa: E402


def step(number: int, tenant: str, tier: str, replicas: int) -> dict:
    return {"step": number, "tenant": tenant, "tier": tier, "replicas": replicas}


def test_a_refusal_lasts_until_the_tenant_is_served_again():
    rows = [step(1, "a", "none", 1), step(1, "b", "small", 5),
            step(2, "a", "none", 2), step(2, "b", "none", 5),
            step(3, "a", "small", 4), step(3, "b", "none", 3),
            step(4, "a", "none", 3), step(4, "b", "small", 5)]
    counted = reruns.refusals(rows)
    assert counted == {"tenant_steps": 8, "refused_steps": 5, "refusals": 3,
                       "replicas_refusing": 1 + 2 + 5 + 3 + 3, "replicas_serving": 5 + 4 + 5}


LEVEL_SETS = ("matrix_level", "matrix_level_mono", "matrix_level_lag", "matrix_level_heldout")


def test_every_arm_runs_on_the_ai_cells_of_its_own_campaign_under_both_plants():
    jobs, both = reruns.jobs(), ("full", "light")
    assert {job.run.workload for job in jobs} == {"ai_cacheable", "ai_uncacheable", "agentic", "mmpp_mixed"}
    assert all(job.run.transition_costs == (job.run.experiment == "matrix_level_lag") for job in jobs)
    arms = Counter((job.run.experiment, job.run.system, job.plant) for job in jobs)
    assert set(arms) == {
        *((e, arm, plant) for e, pair in reruns.ARMS.items() for arm in pair for plant in both),
        *((e, way, plant) for e in LEVEL_SETS for way in reruns.OTHER_WAYS for plant in both),
        *(("matrix_jointness", "jcac_converged_no_veto", plant) for plant in both),
        *((e, "jcac_level_ratchet_no_veto", plant) for e in ("matrix_level2", "matrix_level2_mono")
          for plant in both),
        *(("matrix_level", arm, plant) for arm in reruns.CORRECTED
          for plant in ("three_quarters", "half", "quarter", "tenth")),
        *(("matrix_level", arm, "light") for pair in reruns.KEEPERS.values() for arm in pair)}
    assert {(e == "matrix_level_heldout", n) for (e, _, _), n in arms.items()} == {(False, 180), (True, 60)}


def test_a_plant_sets_how_much_of_a_refused_requests_work_the_replicas_do():
    assert reruns.WORK == {"full": 1.0, "three_quarters": 0.75, "half": 0.5, "quarter": 0.25, "tenth": 0.1,
                           "light": 0.05}
    for job in reruns.jobs():
        assert dict(job.run.model_form).get("wu_tier_none", 1.0) == reruns.WORK[job.plant]


def test_only_the_jobs_without_a_row_are_missing():
    jobs = reruns.jobs()[:5]
    held = pd.DataFrame([{"experiment": j.run.experiment, "plant": j.plant, "system": j.run.system,
                          **{key: getattr(j.run, key) for key in reruns.CELL_KEYS}} for j in jobs[:3]])
    assert reruns.missing(jobs, held) == jobs[3:]


def test_every_refusal_has_one_cause():
    stays = reruns.Refusal(begins=False, joint_serves=False, joint_adds=False, tier_serves=True, replicas_wanted=-1)
    began = replace(stays, begins=True, joint_serves=True, tier_serves=False, replicas_wanted=2)
    clash = replace(stays, joint_serves=True, joint_adds=True)
    stuck = replace(clash, tier_serves=False, replicas_wanted=0)
    assert reruns.causes([stays, began, began, clash, stuck, stuck, stuck]) == {
        "joint_refuses_too": 1, "begun": 2, "clash": 1, "no_knob_alone": 3,
        "begun_adding_replicas": 2, "clash_dropping_replicas": 1, "joint_adds_replicas": 4}
    assert set(reruns.causes([]).values()) == {0}


def test_the_other_ways_are_the_campaigns_controllers_with_another_search():
    for pair in reruns.PLANNERS:
        assert reruns.other_way(reruns.ALWAYS[pair]).params == reruns.SYSTEMS[pair[1]].params
        assert reruns.CONTROLLERS[reruns.ALWAYS[pair]] is reruns.NoVeto
    joint = reruns.SYSTEMS[reruns.CORRECTED[0]].params
    for way in (reruns.TIER_FIRST, reruns.REPLICAS_FIRST, reruns.KNOBWISE):
        assert reruns.other_way(way).params == {**joint, "knob_search": "knobwise"}


def test_the_keepers_differ_from_levels_controller_in_the_switching_penalty_alone():
    """Between LEVEL's half a replica-step and the published 0.05, which is 3.75 of them."""
    assert list(reruns.KEEPERS) == [1.0, 1.5, 2.5, 3.75]
    half, published = (reruns.SYSTEMS[pair[0]].params for pair in (reruns.CORRECTED, reruns.RATCHET))
    assert half["switch_penalty"] == pytest.approx(0.5 * reruns.REPLICA_STEP)
    assert "switch_penalty" not in published and 3.75 * reruns.REPLICA_STEP == pytest.approx(0.05)
    for steps, pair in reruns.KEEPERS.items():
        for keeper, arm in zip(pair, reruns.CORRECTED, strict=True):
            params = reruns.other_way(keeper).params
            assert params.pop("switch_penalty") == pytest.approx(steps * reruns.REPLICA_STEP)
            assert params == {k: v for k, v in reruns.SYSTEMS[arm].params.items() if k != "switch_penalty"}


def light_cell(system: str, steps: int) -> reruns.Job:
    """A short agentic cell with the monotone row, where separate search falls into the trap."""
    cell = next(job for job in reruns.jobs()
                if job.run.experiment == "matrix_level_mono" and job.plant == "light"
                and job.run.workload == "agentic" and job.run.cluster_size == "large")
    return replace(cell, run=replace(cell.run, system=system, steps=steps))


@pytest.mark.parametrize("way, order", [(reruns.REPLICAS_FIRST, ["replicas", "cache", "tier"]),
                                        (reruns.TIER_FIRST, ["tier", "cache", "replicas"])])
def test_one_round_asks_every_knob_once_and_each_sees_what_was_decided_before(way, order, monkeypatch):
    asked, candidates = [], reruns.JCACController._knob_candidates

    def watched(self, tid, base, held, knob):
        asked.append((knob, held == base))
        return candidates(self, tid, base, held, knob)

    monkeypatch.setattr(reruns.JCACController, "_knob_candidates", watched)
    monkeypatch.setattr(reruns.simulate, "JCACController", reruns.CONTROLLERS[way])
    monkeypatch.setitem(reruns.SYSTEMS, way, reruns.other_way(way))
    reruns.sim_backend.execute(replace(light_cell(way, 10).run, store_timeseries=False))
    rounds = [asked[i:i + 3] for i in range(0, len(asked), 3)]
    assert len(rounds) > 50 and all([knob for knob, _ in once] == order for once in rounds)
    assert all(first[1] for first, _, _ in rounds) and not all(last[1] for _, _, last in rounds)


def test_without_the_veto_the_answers_are_carried_out_even_if_staying_is_better(monkeypatch):
    seen = []

    class Watched(reruns.NoVeto):
        def _best_for_tenant_decoupled(self, tid, chosen, horizons, origin=None, cost_horizons=None):
            best = super()._best_for_tenant_decoupled(tid, chosen, horizons, origin, cost_horizons)
            assert self.converge_sweeps
            if self._plan_origin[tid] == "search":
                judged = reruns.JCACController._best_for_tenant_decoupled(
                    self, tid, chosen, horizons, origin, cost_horizons)
                self._last_plan_ctx = (chosen, horizons, origin, cost_horizons)
                answers = [reruns.knob_alone(self, tid, knob) for knob in ("replicas", "cache", "tier")]
                seen.append((best, judged, chosen[tid], (answers[0].replicas, answers[1].cache_mb, answers[2].tier)))
            return best

    monkeypatch.setattr(reruns.simulate, "JCACController", Watched)
    monkeypatch.setitem(reruns.SYSTEMS, reruns.NO_VETO, reruns.other_way(reruns.NO_VETO))
    reruns.sim_backend.execute(replace(light_cell(reruns.NO_VETO, 40).run, store_timeseries=False))
    assert all((best.replicas, best.cache_mb, best.tier) == answers for best, _, _, answers in seen)
    assert all(judged in (best, stay) for best, judged, stay, _ in seen)
    assert any(judged != best for best, judged, _, _ in seen)


@pytest.fixture(scope="module")
def measured() -> dict[str, dict]:
    """One short cell under LEVEL's two searches and the other ways of deciding."""
    return {system: reruns.measure(light_cell(system, 60)) for system in (*reruns.CORRECTED, *reruns.OTHER_WAYS)}


CAUSES = ("joint_refuses_too", "begun", "clash", "no_knob_alone")


def test_the_causes_cover_every_refused_step(measured):
    for system, row in measured.items():
        assert sum(row[cause] for cause in CAUSES) == row["refused_steps"], system


def test_a_joint_plan_never_refuses_what_a_joint_search_would_serve(measured):
    joint = measured["jcac_level"]
    assert joint["joint_refuses_too"] == joint["refused_steps"]


def test_two_loops_that_act_at_once_refuse_what_one_after_the_other_would_serve(measured):
    separate, in_turn = measured["jcac_level_decoupled"], measured[reruns.KNOBWISE]
    assert separate["begun"] > 0 and separate["clash"] > 0 and separate["no_knob_alone"] > 0
    assert in_turn["refused_steps"] < separate["refused_steps"]


def test_a_knob_alone_picks_what_separate_search_picks():
    """The replica and the tier of a separate plan are the two answers of the knobs on their own."""
    seen = []

    class Watched(reruns.JCACController):
        def _best_for_tenant_decoupled(self, tid, chosen, horizons, origin=None, cost_horizons=None):
            best = super()._best_for_tenant_decoupled(tid, chosen, horizons, origin, cost_horizons)
            self._last_plan_ctx = (chosen, horizons, origin, cost_horizons)
            if self._plan_origin[tid] == "search" and best != chosen[tid]:
                seen.append((best, *(reruns.knob_alone(self, tid, knob) for knob in ("replicas", "tier"))))
            return best

    job = next(j for j in reruns.jobs() if j.run.system == "jcac_level_decoupled" and j.plant == "light")
    published = reruns.simulate.JCACController
    reruns.simulate.JCACController = Watched
    try:
        reruns.sim_backend.execute(replace(job.run, steps=20, store_timeseries=False))
    finally:
        reruns.simulate.JCACController = published
    assert len(seen) > 20
    assert all((best.replicas, best.tier) == (replicas.replicas, tier.tier) for best, replicas, tier in seen)


def test_measuring_leaves_the_registry_and_the_controller_as_they_were(measured):
    assert not set(reruns.OTHER_WAYS) & set(reruns.SYSTEMS)
    assert reruns.simulate.JCACController is reruns.JCACController


def test_a_run_is_the_level_fields_own_run(measured):
    """The instrument only looks: the same cell gives the metrics the level-field run gives."""
    job = next(j for j in reruns.jobs() if j.run.system == "jcac_level_decoupled" and j.plant == "light")
    short = replace(job.run, steps=20)
    plain = reruns.sim_backend.execute(replace(short, store_timeseries=False))["metrics"]
    seen = reruns.measure(replace(job, run=short))
    assert {name: seen[name] for name in reruns.METRICS} == {name: plain[name] for name in reruns.METRICS}


# --- The analysis, on made-up runs ------------------------------------------

JOINT, APART = reruns.CORRECTED
JOINT_ARMS, SEPARATE_ARMS = zip(*reruns.PLANNERS, strict=True)
COST = {**dict.fromkeys(JOINT_ARMS, 1.0), reruns.KNOBWISE: 1.2, reruns.REPLICAS_FIRST: 1.3,
        **dict.fromkeys(SEPARATE_ARMS, 1.6), reruns.TIER_FIRST: 1.7, **dict.fromkeys(reruns.ALWAYS.values(), 1.8),
        **{arm: cost for steps, pair in reruns.KEEPERS.items() for arm, cost in zip(pair, (1.0, 1.0 + 0.1 / steps))}}
NOT_COUNTED = ["shed_request_share", "cost_per_served_request"]     # what JOINTNESS's export does not hold


def run(experiment: str, plant: str, system: str, workload: str, rep: int) -> dict:
    refused = 40 if system in SEPARATE_ARMS else 10
    missed = 10 if system in SEPARATE_ARMS else 0    # refused steps per cause that a joint search would serve
    return {"experiment": experiment, "plant": plant, "system": system, "workload": workload,
            "tenant_mix": "uniform", "cluster_size": "small", "rep": rep, "seed": rep,
            "total_cost_usd": COST[system] + 0.01 * rep, "mean_violation": 0.1, "mean_jain": 1.0, "mean_excess": 0.0,
            "tier_none_step_share": refused / 100, "shed_request_share": 0.0, "cost_per_served_request": 0.001,
            "steps": 100, "tenant_steps": 100, "refused_steps": refused, "refusals": 4,
            "replicas_refusing": 2 * refused, "replicas_serving": 5 * (100 - refused),
            "joint_refuses_too": refused - 3 * missed, "begun": missed, "clash": missed, "no_knob_alone": missed,
            "begun_adding_replicas": missed, "clash_dropping_replicas": missed // 2, "joint_adds_replicas": missed}


@pytest.fixture
def made_up() -> pd.DataFrame:
    cells = list(product(("agentic", "chat"), (0, 1)))
    arms = {e: (*pair, *(reruns.OTHER_WAYS if e in reruns.OTHER_WAYS_ON else (reruns.ALWAYS[pair],)))
            for e, pair in reruns.ARMS.items()}
    rows = [run(e, plant, s, w, rep) for e in arms for w, rep in cells for plant in reruns.PLANTS for s in arms[e]]
    between = [(plant, s) for plant in reruns.BETWEEN for s in reruns.CORRECTED]
    between += [("light", s) for pair in reruns.KEEPERS.values() for s in pair]
    return pd.DataFrame(rows + [run(reruns.BETWEEN_ON, plant, s, w, rep) for w, rep in cells for plant, s in between])


def as_earlier(runs: pd.DataFrame, monkeypatch: pytest.MonkeyPatch) -> pd.DataFrame:
    """What the campaigns' exports and sections 14 and 15 would hold if they were equal to `runs`."""
    again = runs[runs.system.isin((*JOINT_ARMS, *SEPARATE_ARMS))].assign(part="refused")
    full, light = (again[again.plant == plant].drop(columns="plant") for plant in reruns.PLANTS)
    monkeypatch.setattr(why.level_field, "registered", lambda e: full[full.experiment == e].drop(columns="experiment"))
    main, main_light = (part[part.experiment == why.MAIN].drop(columns=["experiment", *NOT_COUNTED])
                        for part in (full, light))
    return why.made_before(light[light.experiment != why.MAIN], main, main_light)


def test_the_gate_compares_every_metric_of_every_run_made_before(made_up, monkeypatch):
    before = as_earlier(made_up, monkeypatch)
    compared = 96 * len(reruns.METRICS) + 16 * (len(reruns.METRICS) - len(NOT_COUNTED))
    assert why.gate(made_up, before) == (compared, 0)
    first = made_up.index[(made_up.plant == "light") & (made_up.system == APART)][0]
    assert why.gate(made_up.assign(steps=made_up.steps.where(made_up.index != first, 99)), before) == (compared, 1)
    with pytest.raises(ValueError, match="no earlier counterpart"):
        why.gate(made_up, before.iloc[1:])


def test_only_the_main_campaign_may_lack_a_metric(made_up, monkeypatch):
    before = as_earlier(made_up, monkeypatch)
    with pytest.raises(ValueError, match="matrix_level: no earlier mean_jain"):
        why.gate(made_up, before.assign(mean_jain=before.mean_jain.where(before.experiment != "matrix_level")))


def test_causes_that_miss_a_refused_step_are_refused(made_up):
    assert (why.totals(made_up).refused_steps == why.totals(made_up)[list(why.CAUSES)].sum(axis=1)).all()
    with pytest.raises(ValueError, match="do not cover"):
        why.totals(made_up.assign(clash=made_up.clash + 1))


def test_a_difference_is_the_mean_over_design_points_and_a_share_of_the_second_arm(made_up):
    (mean, low, high), share = why.versus(made_up, "matrix_level", "light", JOINT, APART)
    assert mean == pytest.approx((COST[JOINT] - COST[APART]) / (100 * 8 * 0.01))
    assert low == pytest.approx(mean) and high == pytest.approx(mean)
    level_cost = (COST[APART] + 0.005) / (100 * 8 * 0.01) + 2 * 0.1       # reps 0 and 1 cost 0.01 apart
    assert share == pytest.approx(mean / level_cost)


def test_each_campaign_is_scored_by_its_own_objective(made_up):
    """JOINTNESS's J divides by 119 steps and sends no bill for a refused request; J_L does both otherwise."""
    billed = made_up.assign(shed_request_share=0.5)
    for runs in (made_up, billed):
        joint, apart = reruns.PUBLISHED
        assert why.versus(runs, why.MAIN, "light", joint, apart)[0][0] == pytest.approx(-0.6 / (119 * 8 * 0.01))
    free, dear = (runs.query("experiment == 'matrix_level'").pipe(why.scored, "matrix_level", "light").score.mean()
                  for runs in (made_up, billed))
    assert dear > free


def test_the_rule_table_sets_separate_search_with_and_without_it_against_joint_search(made_up):
    rows = [line for line in why.rule_table(made_up) if line.startswith("| ") and "light refusals" in line]
    assert [line.split(" | ")[:2] for line in rows] == [
        ["| JOINTNESS", "main matrix"], ["| LEVEL", "main matrix"], ["| LEVEL", "monotone agent row"],
        ["| LEVEL", "replicas late"], ["| LEVEL", "held-out"], ["| LEVEL2", "main matrix"],
        ["| LEVEL2", "monotone agent row"]]
    for line, norm in zip(rows, (9.52, *[8] * 6), strict=True):
        cells = line.split(" | ")
        assert [cells[i].split(" ")[0] for i in (3, 5, 7)] == [
            f"{difference / norm:+.4f}" for difference in (1.0 - 1.6, 1.0 - 1.8, 1.6 - 1.8)]


def test_the_section_describes_every_search_and_states_its_gate(made_up, monkeypatch):
    text = "\n".join(why.section(made_up, as_earlier(made_up, monkeypatch)))
    assert text.startswith("## 19. Why separate search refuses more")
    assert "**Validity gate: HOLDS.**" in text
    for campaign in ("JOINTNESS", "LEVEL", "LEVEL2"):
        assert f"| {campaign} | main matrix | separate | light refusals | 40.0% | 10.0 | 2.0 | 5.0 |" in text
    assert "| LEVEL | main matrix | light refusals | 160 | 25.0% | 25.0% | 25.0% | 25.0% |" in text
    assert "add replicas in 100.0% of the steps in which a refusal begins, and drop some in 50.0%" in text
    assert text.count("| once round, replicas first |") == 8
    assert "In LEVEL's four sets of runs with light refusals" in text
    assert "| 0.50 | 10.0% | 40.0% |" in text


def test_every_way_of_deciding_is_set_against_separate_and_joint_search(made_up):
    rows = [line for line in why.ways_table(made_up, why.totals(made_up))
            if line.startswith("| main matrix | light refusals |")]
    assert len(rows) == 6
    first = next(line for line in rows if "once round, replicas first" in line)
    against = (COST[reruns.REPLICAS_FIRST] - COST[APART]) / 8
    only_joint = (COST[JOINT] - COST[reruns.REPLICAS_FIRST]) / 8
    assert f"| 10.0% | 2.5 | {(COST[reruns.REPLICAS_FIRST] + 0.005) / 8 + 0.2:.4f} | 50% | {against:+.4f} " in first
    assert f"| {only_joint:+.4f} " in first
    separate = next(line for line in rows if "(separate search)" in line)
    assert "| 40.0% | 10.0 |" in separate and "| — | — |" in separate


def test_the_ways_table_prints_how_much_of_joint_searchs_gain_a_way_recovers(made_up):
    lines = why.ways_table(made_up, why.totals(made_up))
    column = lines[0].split(" | ").index("recovers of joint search's gain")
    recovers = {line.split(" | ")[2]: line.split(" | ")[column] for line in lines
                if line.startswith("| main matrix | light refusals |")}
    assert list(recovers.values()) == ["-33%", "0%", "-17%", "50%", "67%", "100%"]


def test_the_penalty_table_goes_from_levels_controller_to_the_published_penalty(made_up):
    rows = [line.strip("| ").split(" | ") for line in why.penalty_table(made_up, why.totals(made_up))
            if line.startswith(("| 0.5", "| 1.", "| 2.", "| 3."))]
    assert [row[0] for row in rows] == ["0.50", "1.00", "1.50", "2.50", "3.75"]
    assert [float(row[4].split(" ")[0]) for row in rows] == pytest.approx(
        [-0.6 / 8, *(-0.1 / steps / 8 for steps in reruns.KEEPERS)], abs=5e-5)
    assert rows[0][1:4] == ["10.0%", "40.0%", "5.0"]


def test_the_work_table_goes_from_all_of_it_to_a_twentieth(made_up):
    rows = [line for line in why.work_table(made_up, why.totals(made_up)) if line.startswith("| 0.") or
            line.startswith("| 1.")]
    assert [line.split("|")[1].strip() for line in rows] == ["1.00", "0.75", "0.50", "0.25", "0.10", "0.05"]
    assert all("| 10.0% | 40.0% |" in line for line in rows)
