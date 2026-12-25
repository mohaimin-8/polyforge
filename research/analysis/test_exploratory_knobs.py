"""What programme 2's tuned controllers do with their knobs: the re-runs, and section 20 built from them."""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analysis_exploratory_knobs as section  # noqa: E402
import exploratory_knobs as reruns  # noqa: E402
from exploratory_reruns import REFUSED_WORK  # noqa: E402

BY_NAME = reruns.CONDITIONS


def test_every_campaign_and_all_its_held_out_runs_run_again():
    folders = {p.name for p in reruns.FULL.iterdir() if p.is_dir()}
    assert {c.folder for c in reruns.CAMPAIGNS} == folders
    jobs = reruns.campaign_jobs(BY_NAME["B own"])
    assert len(jobs) == len(set(jobs)) == 5 * 120
    assert {j.workload for j in jobs} == set(reruns.protocol.pick_workloads("evaluation"))


@pytest.mark.parametrize("name", [c.name for c in reruns.CAMPAIGNS])
def test_a_campaign_condition_is_the_campaign_in_its_folder(name):
    condition = BY_NAME[name]
    config = json.loads((reruns.FULL / condition.folder / "tuned.json").read_text(encoding="utf-8"))["settings"]
    assert (config["plant"], config["mix"], config["budget"]) == (condition.plant, condition.mix, condition.budget)
    assert config["quality_weight"] == condition.quality == 0.0 and condition.load == 1.0


def test_a_run_comes_back_with_the_score_the_campaign_recorded():
    job = next(j for j in reruns.campaign_jobs(BY_NAME["B native"]) if j.arm == "per_knob")
    before = section.recorded().set_index(["condition", "arm", "workload"]).loc[(job.condition, job.arm, job.workload)]
    row = reruns.run(job)
    assert row["J"] == pytest.approx(before.J, abs=1e-12)
    assert row["tenant_steps"] == 8 * 120 and row["intervals"] == 8 * 119
    assert row["tier_small"] + row["tier_mid"] + row["tier_large"] + row["tier_none"] == row["tenant_steps"]


def test_load_divides_the_replicas_capacity_and_changes_nothing_else():
    plain, loaded = (reruns.run_of(BY_NAME[n], "pop002") for n in ("B own", "B load"))
    form, heavier = dict(plain.model_form), dict(loaded.model_form)
    assert heavier.pop("replica_capacity_wu") == form.pop("replica_capacity_wu") / reruns.LOAD
    assert form == heavier
    assert dataclasses.replace(loaded, model_form=plain.model_form) == plain        # the seed, so the demand, too


@pytest.mark.parametrize("name", ["A own", "B native", "B quality"])
def test_a_setting_without_load_runs_wp9s_own_run(name):
    condition = BY_NAME[name]
    args = reruns.tune.parse_args(["--plant", condition.plant, "--mix", condition.mix, "--budget", condition.budget])
    assert reruns.run_of(condition, "pop002") == reruns.tune.build_runs(args, ["pop002"])["pop002"]


def test_each_setting_draws_wp9s_first_configurations():
    for name, priced in (("B load", 0.0), ("B quality", reruns.QUALITY)):
        for arm in reruns.arms.TUNED:
            drawn = reruns.configurations(BY_NAME[name], arm)
            assert list(drawn) == reruns.arms.sample_configs(arm, 64, reruns.tune.DEFAULT_SEED, priced)[:reruns.CONFIGS]
    assert "quality_weight" not in reruns.configurations(BY_NAME["B load"], "joint")[0]
    assert reruns.configurations(BY_NAME["B quality"], "joint")[0]["quality_weight"] == reruns.QUALITY


def test_tuning_and_evaluation_share_no_workload():
    condition = BY_NAME["B load"]
    tuning = reruns.tuning_jobs(condition)
    held_out = reruns.evaluation_jobs({(condition.name, "joint"): 3})
    assert len(tuning) == 5 * reruns.CONFIGS * reruns.TUNING_WORKLOADS and len(held_out) == 120
    assert not {j.workload for j in tuning} & {j.workload for j in held_out}
    assert {j.arm for j in reruns.tuning_jobs(BY_NAME[section.WIDE])} == {"joint", "per_knob"}


def test_the_sweep_changes_only_the_load_and_runs_only_the_searches():
    whole = BY_NAME["B load"]
    loads = {c.load for c in reruns.SWEEP}
    assert {1.0, *loads, whole.load} == {1.0, 2.0, 4.0, 8.0, 16.0, 32.0}      # 1 is the campaign "B own"
    for condition in reruns.SWEEP:
        assert dataclasses.replace(condition, name=whole.name, load=whole.load, searches_only=False) == whole
        assert reruns.arms_of(condition) == ("joint", "per_knob", "one_knob")
        assert condition.name not in section.NARROW                         # the expectation is not about these


@pytest.mark.parametrize("name", ["B load", "B load and quality"])
def test_the_whole_tuning_budget_is_the_campaigns_and_changes_nothing_else(name):
    whole, small = BY_NAME[f"{name}, whole tuning budget"], BY_NAME[name]
    tuned = reruns.FULL / BY_NAME["B own"].folder / "tuned.json"
    campaign = json.loads(tuned.read_text(encoding="utf-8"))["settings"]
    assert (whole.configs, whole.tuning) == (campaign["configs"], campaign["tuning_n"]) == (64, 120)
    assert dataclasses.replace(whole, name=small.name, configs=small.configs, tuning=small.tuning) == small
    for arm in reruns.arms.TUNED:
        assert reruns.configurations(whole, arm)[:reruns.CONFIGS] == reruns.configurations(small, arm)
    jobs = reruns.tuning_jobs(whole)
    assert len(jobs) == len(set(jobs)) == 5 * 64 * 120
    assert {j.workload for j in jobs} == set(campaign["tuning_workloads"])


def test_on_plant_b_it_does_not_matter_what_a_refused_request_leaves_on_the_replicas(monkeypatch):
    """Sections 14 to 19 turn on that share. Here a tenant's replicas serve its AI requests and nothing else, so
    while those are refused nobody feels the load."""
    job, whole = reruns.Job("B load", "evaluation", "per_knob", 1, "pop007"), reruns.run_of
    full = reruns.run(job)
    monkeypatch.setattr(reruns, "run_of", lambda *a: dataclasses.replace(
        whole(*a), model_form=(*whole(*a).model_form, *REFUSED_WORK)))
    assert reruns.run(job) == full and full["tier_none"] > 100


def planner(condition: str) -> reruns.Planner:
    run = reruns.run_of(BY_NAME[condition], "pop002")
    built = []
    with reruns.planners_of(BY_NAME[condition], None):
        make = reruns.arms.FACTORIES["wp9_planner"]
        reruns.arms.FACTORIES["wp9_planner"] = lambda *a, **k: built.append(make(*a, **k)) or built[-1]
        reruns.arms.execute("joint", {}, dataclasses.replace(run, steps=2), "enforced")
    return built[0]


def test_the_step_is_the_published_one_or_eight_replicas_and_any_cache():
    published = reruns.arms.FACTORIES["wp9_planner"]
    narrow, wide = planner("B load"), planner(section.WIDE)
    assert reruns.arms.FACTORIES["wp9_planner"] is published
    assert sorted(narrow._delta_replicas) == list(range(-2, 3))
    assert sorted(wide._delta_replicas) == list(range(-8, 9))
    levels = wide._cache_candidates(128)
    assert min(levels) == 0 and max(levels) == 1024 and len(narrow._cache_candidates(128)) < len(levels)


def test_only_the_joint_arms_held_out_runs_keep_the_index():
    job = reruns.Job("B load", "evaluation", "per_knob", 0, "pop002")
    assert "decisions" not in reruns.run(job)
    assert reruns.Planner.log is None


def test_what_a_run_did_with_its_knobs_is_counted_per_tenant():
    rows = pd.DataFrame([("a", 0, 1, 128, "small"), ("a", 1, 3, 64, "small"), ("a", 2, 3, 64, "none"),
                         ("b", 0, 2, 128, "mid"), ("b", 1, 2, 128, "mid"), ("b", 2, 2, 128, "large")],
                        columns=["tenant", "step", *reruns.KNOBS])
    use = reruns.use_of_knobs(rows.sample(frac=1, random_state=1))
    assert (use["tenant_steps"], use["intervals"], use["one_replica"], use["replicas"], use["start_cache"]) == \
        (6, 4, 1, 13, 4)
    assert [use[f"tier_{t}"] for t in ("small", "mid", "large", "none")] == [2, 2, 1, 1]
    assert [use[f"moved_{k}"] for k in reruns.KNOBS] == [1, 1, 2] and use["moved_two"] == 1


def test_the_index_is_summed_over_the_decisions_theorem_1_covers():
    log = [{"theorem1_applies": True, "loss": 0.1, "index": 0.3, "phi_joint": -2.0, "disagree_with_loss": True},
           {"theorem1_applies": True, "loss": 0.5, "index": 0.2, "phi_joint": 1.0, "disagree_with_loss": True},
           {"theorem1_applies": False, "loss": None, "index": None, "phi_joint": None, "disagree_with_loss": False}]
    got = reruns.index_of(log)
    assert (got["decisions"], got["inside"], got["violations"], got["costly"]) == (3, 2, 1, 2)
    assert (got["index_sum"], got["loss_sum"], got["phi_sum"]) == pytest.approx((0.5, 0.6, 3.0))


def test_a_setting_is_saved_in_place_of_its_earlier_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(reruns, "CSV", tmp_path / "knobs.csv.gz")
    row = {"condition": "B load", "phase": "tuning", "arm": "joint", "config": 0, "workload": "pop001", "J": 0.5}
    assert reruns.save([row, {**row, "workload": "pop000"}]) == 2
    assert reruns.save([{**row, "condition": "B own"}]) == 3
    assert reruns.save([{**row, "J": 0.25}]) == 2
    again = section.load_runs()
    assert list(again.condition) == ["B own", "B load"] and list(again.J) == [0.5, 0.25]
    assert reruns.save([{**row, "phase": "reference", "arm": "lb2", "J": 0.1}]) == 3    # beside the runs, not over them


def test_a_refusal_is_asked_whether_a_joint_search_would_have_served(tmp_path, monkeypatch):
    monkeypatch.setattr(reruns, "CSV", tmp_path / "knobs.csv.gz")
    whole = reruns.run_of
    monkeypatch.setattr(reruns, "run_of", lambda *a: dataclasses.replace(whole(*a), steps=25))
    held_out = [reruns.Job("B load", "evaluation", arm, 0, "pop005") for arm in ("joint", "per_knob", "rules")]
    made = {job.arm: reruns.run(job) for job in held_out}
    reruns.save(list(made.values()))
    jobs = reruns.refusal_jobs(BY_NAME["B load"])
    assert {(j.arm, j.phase, j.config, j.workload) for j in jobs} == {
        (arm, "refusals", 0, "pop005") for arm in ("joint", "per_knob")}
    for row in (reruns.refusals(job)[0] for job in jobs):
        assert row["J"] == made[row["arm"]]["J"]                    # looking changes nothing
        assert 0 <= row["would_serve"] <= row["after_missed"] <= row["refusing"] >= row["at_one"] >= 0
        assert row["refusing"] >= made[row["arm"]]["tier_none"] > 0 or row["arm"] == "joint"
        assert row["arm"] != "joint" or row["after_missed"] == 0    # a joint search has just refused them
    assert reruns.Planner.log is None and not reruns.Planner.only_refusals


def test_a_missed_chance_counts_until_the_tenant_is_served_again():
    log = [{"a": (False, 3), "b": (True, 4)}, {"a": (True, 1), "b": (False, 2)}, {"a": (False, 1)}, {},
           {"a": (False, 1), "b": (False, 1)}]                      # one entry per plan: who is refused
    assert reruns.refusal_counts(log) == {"refusing": 7, "would_serve": 2, "after_missed": 4, "at_one": 4}
    assert reruns.refusal_counts([{}, {}]) == {"refusing": 0, "would_serve": 0, "after_missed": 0, "at_one": 0}


def test_a_reference_line_is_wp9s_own_of_the_settings_run(monkeypatch):
    asked = []

    def lines(job: dict) -> dict:
        asked.append(job)
        return {"static": 0.3, "lb0": 0.1, "lb1": 0.15, "lb2": 0.2, "ub": 0.25}

    monkeypatch.setattr(reruns.tune, "_reference", lines)
    jobs = reruns.reference_jobs(BY_NAME["B load"])
    assert [j.workload for j in jobs] == list(reruns.protocol.pick_workloads("evaluation"))
    rows = reruns.reference(jobs[0])
    assert [(r["phase"], r["arm"], r["J"]) for r in rows] == [("reference", "static", 0.3), ("reference", "lb2", 0.2)]
    assert asked == [{"run": reruns.run_of(BY_NAME["B load"], jobs[0].workload), "iterations": 120}]


# --- Section 20 -------------------------------------------------------------

def scored(condition: str, arm: str, scores: list[float], **counts) -> pd.DataFrame:
    zero = {s: 0.0 for s in section.SCORES[1:]}
    rows = [{"condition": condition, "phase": "evaluation", "arm": arm, "config": 0, "workload": w, "J": j, **zero,
             **counts} for w, j in zip(reruns.protocol.pick_workloads("evaluation"), scores, strict=False)]
    return pd.DataFrame(rows)


def test_a_gain_is_positive_where_joint_control_is_better():
    rows = pd.concat([scored("B load", "joint", [1.0, 1.0, 1.0]), scored("B load", "per_knob", [1.5, 1.2, 0.9])])
    got = section.gains(rows.sample(frac=1, random_state=2)).iloc[0]
    assert got.arm == "per_knob" and got.gain == pytest.approx(0.2) and got.percent == pytest.approx(20.0)
    assert (got.better, got.worse) == (2, 1) and got.low <= got.gain <= got.high


def test_the_gain_is_split_by_whether_the_other_arm_refused_for_longer():
    rows = pd.concat([scored("B load", "joint", [1.0, 1.0, 1.0, 1.0], tier_none=1),
                      scored("B load", "per_knob", [1.6, 1.4, 1.1, 1.0]).assign(tier_none=[3, 2, 1, 0])])
    got = section.by_refusals(rows).iloc[0]
    assert (got.longer, got.others) == (2, 2)                       # equally long is not longer
    assert (got.gain_longer, got.gain_others) == pytest.approx((0.5, 0.05))


def test_the_share_of_the_gain_where_the_other_arm_refused_for_longer_weighs_every_workload():
    split = pd.DataFrame([
        {"condition": "B load 4", "arm": "per_knob", "longer": 60, "gain_longer": 0.02, "others": 60,
         "gain_others": 0.0},
        {"condition": "B load", "arm": "per_knob", "longer": 120, "gain_longer": 0.05, "others": 0,
         "gain_others": float("nan")},
        {"condition": "B load 2", "arm": "per_knob", "longer": 20, "gain_longer": 0.01, "others": 100,
         "gain_others": 0.024},
        {"condition": "B quality", "arm": "per_knob", "longer": 1, "gain_longer": 9.0, "others": 119,
         "gain_others": 9.0},
        {"condition": "B load", "arm": "one_knob", "longer": 60, "gain_longer": 9.0, "others": 60,
         "gain_others": 9.0}])
    assert section.gain_where_longer(split, "per_knob") == pytest.approx((200, 100 * (1.2 + 6 + 0.2) / 9.8))


def test_the_two_tuning_budgets_stand_side_by_side():
    scores = {"B load": (1.0, 1.2), "B load and quality": (2.0, 2.0)}
    whole = {f"{name}, whole tuning budget": (j - 0.1, p - 0.2) for name, (j, p) in scores.items()}
    runs = pd.concat([scored(name, arm, [score] * 120) for name, both in {**scores, **whole}.items()
                      for arm, score in zip(("joint", "per_knob"), both, strict=True)])
    got = section.budgets(runs).set_index(["condition", "arm"])
    assert list(got.index) == [(name, arm) for name in scores for arm in ("joint", "per_knob")]
    assert tuple(got.loc[("B load", "joint"), ["J_small", "J_whole"]]) == pytest.approx((1.0, 0.9))
    row = got.loc[("B load", "per_knob")]
    assert (row.J_small, row.J_whole, row.small, row.whole) == pytest.approx((1.2, 1.0, 20.0, 100 / 9))
    assert row.whole_low <= row.whole <= row.whole_high
    table = section.budget_table(section.budgets(runs))
    assert table[2] == "| B load | joint | 1.0000 | 0.9000 | — | — |"
    assert table[3].startswith("| B load | per-knob | 1.2000 | 1.0000 | +20.0% | +11.1% [")


def test_the_sweep_runs_from_the_campaigns_load_upwards():
    settings = [BY_NAME["B own"], *reruns.SWEEP, BY_NAME["B load"]]
    counts = {"tenant_steps": 960, "tier_none": 96, "replicas": 1920}
    runs = pd.concat([scored(c.name, arm, [1.0 + c.load * extra] * 120, **counts) for c in settings
                      for arm, extra in (("joint", 0.0), ("per_knob", 0.01), ("one_knob", 0.005))])
    got = section.sweep(runs, {"median": 7.5})
    assert list(got.load) == [1, 2, 4, 8, 16, 32]
    assert got.per_knob.tolist() == pytest.approx([1.0 * n for n in (1, 2, 4, 8, 16, 32)])      # % of J(joint)
    assert got.one_knob.iloc[-1] == pytest.approx(16.0) and got.demand.iloc[-1] == pytest.approx(2.4)
    assert got.refused_per_knob.tolist() == pytest.approx([10.0] * 6) and (got.replicas == 2.0).all()


def test_headroom_is_what_lies_between_the_best_fixed_plan_and_the_bound():
    workloads = reruns.protocol.pick_workloads("evaluation")
    lines = pd.DataFrame([{"condition": "B load", "phase": "reference", "arm": arm, "workload": w, "J": j}
                          for w in workloads for arm, j in (("static", 0.5), ("lb2", 0.4))])
    joint = [scored(name, "joint", [score] * 120) for name, score in
             (*((c.name, 0.2) for c in reruns.CAMPAIGNS), ("B load", 0.45))]
    got = section.headroom(pd.concat([lines, *joint]))
    assert list(got.index) == [*(c.name for c in reruns.CAMPAIGNS), "B load"]
    assert tuple(got.loc["B load", ["static", "lb2", "percent", "joint"]]) == pytest.approx((0.5, 0.4, 20.0, 0.45))
    assert got.percent[:-1].between(0, 3).all()          # the campaigns' own lines: next to nothing to win
    with pytest.raises(ValueError, match="B load: not one reference per held-out workload"):
        section.headroom(pd.concat([lines.head(3), *joint]))


def test_the_refusals_come_with_the_scores_of_the_runs_they_look_at():
    runs = pd.concat([scored("B load", arm, [1.0, 2.0], tier_none=30) for arm in ("joint", "per_knob")])
    looks = runs.assign(phase="refusals", refusing=30, would_serve=[0, 0, 10, 20], after_missed=[0, 0, 15, 30],
                        at_one=[30, 0, 15, 0])
    got = section.refusals_by_cause(pd.concat([runs, looks]))
    assert [tuple(r)[1:] for r in got.itertuples()] == [
        ("B load", "joint", 60, 0, 0, 30), ("B load", "per_knob", 60, 30, 45, 15)]
    assert section.cause_table(got)[3] == "| B load | per-knob | 60 | 50.0% | 75.0% | 25.0% |"
    with pytest.raises(ValueError, match="another score"):
        section.refusals_by_cause(pd.concat([runs, looks.assign(J=0.0)]))


def test_an_empty_group_has_a_dash_and_no_number():
    split = pd.DataFrame([{"condition": "B load", "arm": "per_knob", "longer": 0, "gain_longer": float("nan"),
                           "others": 120, "gain_others": 0.001}])
    causes = pd.DataFrame([{"condition": "B load", "arm": "joint", "refusing": 0.0, "would_serve": 0.0,
                            "after_missed": 0.0, "at_one": 0.0}])
    assert section.refusal_table(split)[2] == "| B load | per-knob | 0 | — | 120 | +0.0010 |"
    assert section.cause_table(causes)[2] == "| B load | joint | 0 | — | — | — |"


def test_an_incomplete_setting_is_refused():
    rows = scored("B own", "joint", [1.0] * 119)
    with pytest.raises(ValueError, match="not one run per held-out workload"):
        section.held_out(rows, (BY_NAME["B own"],))


def test_the_gate_sees_a_changed_score_and_a_missing_run():
    before = scored("B own", "joint", [1.0, 2.0])
    assert section.gate(before, before) == (10, 0.0)
    assert section.gate(before.assign(J=[1.0, 2.5]), before) == (10, 0.5)
    with pytest.raises(ValueError, match="2 runs, 1 recorded"):
        section.gate(before, before.head(1))


@pytest.mark.parametrize("narrow, wide, verdict", [
    (1.0, 3.0, "held"), (5.0, 3.0, "did not hold"), (5.0, 9.0, "half held"), (1.0, 0.5, "half held")])
def test_the_outcome_says_what_became_of_the_expectation(narrow, wide, verdict):
    percent = {**{name: narrow for name in section.NARROW}, section.WIDE: wide}
    by = pd.DataFrame([{"condition": name, "arm": "per_knob", "percent": p} for name, p in percent.items()])
    text = section.outcome(by)
    assert f"before these runs {verdict}:" in text
    assert ("not below 2% everywhere" in text) == (narrow >= 2)


def test_the_expectation_is_the_one_written_before_the_runs():
    said = " ".join(reruns.__doc__.split())
    assert f"stays below {section.EXPECTED_BELOW:g}% of J at two-replica steps" in said
    assert "larger at eight-replica steps where load and quality are both on" in said
