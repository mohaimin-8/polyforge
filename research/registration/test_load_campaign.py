"""The load test (PROTOCOL_LOAD.md): its workloads and seeds, its runs, and the tests of its design."""

from __future__ import annotations

import copy
import dataclasses
import json
import math
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis")]
import exploratory_knobs as knobs  # noqa: E402
import load_campaign as campaign  # noqa: E402
import load_score as scorer  # noqa: E402

MASTER, OTHER = "ab" * 32, "cd" * 32
DESIGN = {
    "workloads": 3, "alpha": 0.05,
    "settings": {"B load": {"plant": "B", "load": 16.0, "arms": {
        "joint": dict(knobs.configurations(knobs.CONDITIONS["B load"], "joint")[3]),
        "per_knob": dict(knobs.configurations(knobs.CONDITIONS["B load"], "per_knob")[3])}}},
    "tests": {
        "more": {"measure": "J", "claim": "2% worse", "contrasts": [{"B load": {"per_knob": 1, "joint": -1.02}}]},
        "alike": {"measure": "J", "claim": "within 2%", "contrasts": [
            {"B load": {"joint": 1.02, "per_knob": -1}}, {"B load": {"per_knob": 1, "joint": -0.98}}]},
        "refuses": {"measure": "refused", "claim": "refuses more",
                    "contrasts": [{"B load": {"per_knob": 1, "joint": -1}}]}}}
SPANNING = {"B load": {"per_knob": 1, "joint": -1}, "priced": {"per_knob": -2, "joint": 2}}


@lru_cache
def workloads(master: str, n: int = 3) -> list[dict]:
    return campaign.draw_workloads(master, n)


# --- Workloads, seeds and runs ----------------------------------------------

def test_the_workloads_are_new_and_follow_from_the_master():
    drawn, longer, other = workloads(MASTER), workloads(MASTER, 5), workloads(OTHER)
    assert drawn == longer[:3] and [w["workload"] for w in drawn] == ["pop2000", "pop2001", "pop2002"]
    assert all(a["tenants"] != b["tenants"] for a, b in zip(drawn, other, strict=True))
    known = json.loads(knobs.protocol.POPULATION.read_text(encoding="utf-8"))["workloads"]
    assert not {w["workload"] for w in drawn} & {w["workload"] for w in known}


def test_every_arm_of_a_workload_sees_the_same_demand():
    design = {**DESIGN, "settings": {**DESIGN["settings"], "again": DESIGN["settings"]["B load"]}}
    jobs = campaign.jobs(MASTER, design, workloads(MASTER))
    assert len(jobs) == len({(j["setting"], j["arm"], j["workload"]) for j in jobs}) == 2 * 2 * 3
    seeds = pd.DataFrame(jobs).groupby("workload").seed
    assert (seeds.nunique() == 1).all() and seeds.first().nunique() == 3
    assert {j["seed"] for j in jobs}.isdisjoint(j["seed"] for j in campaign.jobs(OTHER, design, workloads(OTHER)))


@pytest.mark.parametrize("arm", ["joint", "per_knob"])
def test_a_run_differs_from_the_exploratory_one_in_workload_and_seed_only(arm, monkeypatch):
    condition, whole = knobs.CONDITIONS["B load"], knobs.run_of
    monkeypatch.setattr(knobs, "run_of", lambda *a: dataclasses.replace(whole(*a), steps=25))
    job = {"setting": "B load", "arm": arm, "workload": "pop002", "seed": knobs.run_of(condition, "pop002").seed}
    got, before = campaign.run(job, DESIGN), knobs.run(knobs.Job("B load", "evaluation", arm, 3, "pop002"))
    assert {k: got[k] for k in before if k in got and k not in ("condition", "phase", "config")} == \
        {k: v for k, v in before.items() if k not in ("condition", "phase", "config")}
    assert got["error"] == "" and set(campaign.METRICS) <= set(got)


def test_a_run_that_raises_is_kept_with_its_error():
    row = campaign.run_or_error({"setting": "B load", "arm": "joint", "workload": "no such one", "seed": 1}, DESIGN)
    assert math.isnan(row["J"]) and row["error"] and row["workload"] == "no such one"


def test_the_campaign_runs_once_and_a_rehearsal_needs_a_folder(tmp_path):
    (tmp_path / campaign.RUNS).write_bytes(b"")
    with pytest.raises(SystemExit, match="runs once"):
        campaign.execute(MASTER, DESIGN, 1, tmp_path, 1)
    with pytest.raises(SystemExit):
        campaign.main(["--rehearsal"])
    with pytest.raises(SystemExit):
        campaign.main(["--out", str(tmp_path)])


# --- The design and the protocol --------------------------------------------

@pytest.mark.parametrize("name", ["B load", "B load and quality"])
def test_the_arms_have_the_configurations_that_wp9s_rule_chose_on_its_whole_tuning_budget(name):
    design, runs = campaign.load_design(), pd.read_csv(knobs.CSV, float_precision="round_trip")
    whole = knobs.CONDITIONS[f"{name}, whole tuning budget"]
    tuning = runs[(runs.condition == whole.name) & (runs.phase == "tuning")]
    assert len(tuning) == 5 * 64 * 120
    chosen = {arm: config for (_, arm), config in knobs.selected(tuning.to_dict("records")).items()}
    assert design["settings"][name]["arms"] == {arm: knobs.configurations(whole, arm)[c] for arm, c in chosen.items()}
    assert dataclasses.replace(campaign.condition_of(design, name), name=whole.name, configs=64, tuning=120) == whole


def test_the_protocol_lists_the_designs_tests_and_sizes():
    design, text = campaign.load_design(), campaign.PROTOCOL.read_text(encoding="utf-8")
    assert list(design["tests"]) == [f"H9{letter}" for letter in "abcdefg"] and design["alpha"] == 0.05
    for name, test in design["tests"].items():
        sums = ", and ".join(scorer.in_words(c, test["measure"]) for c in test["contrasts"])
        assert f"| {name} | {scorer.setting_of(test)} | {test['claim']} | {sums} |" in text
    assert f"one Holm family of {len(design['tests'])}, alpha {design['alpha']:g}" in text
    runs = sum(len(s["arms"]) for s in design["settings"].values()) * design["workloads"]
    assert f"2 x 5 x {design['workloads']} = {runs:,} runs" in text


# --- The tests of the design ------------------------------------------------

def made(joint: list[float], per_knob: list[float], refused: tuple[int, int] = (10, 20)) -> pd.DataFrame:
    rows = [{"setting": "B load", "arm": arm, "workload": f"pop{2000 + i}", "seed": i, "J": j,
             "tier_none": none + step * i % 5, "tenant_steps": 100, "error": ""}
            for arm, scores, none, step in (("joint", joint, refused[0], 1), ("per_knob", per_knob, refused[1], 2))
            for i, j in enumerate(scores)]
    return pd.DataFrame(rows)


def around(center: float, shift: float = 0.0) -> list[float]:
    return list(center + 0.01 * np.sin(np.arange(40) + shift))


def test_a_contrast_is_one_weighted_sum_per_workload():
    at = scorer.per_workload(made([1.0, 2.0], [1.5, 2.5]), "J")
    assert list(scorer.value_of({"B load": {"per_knob": 1, "joint": -1.02}}, at)) == pytest.approx([0.48, 0.46])
    refused = scorer.per_workload(made([1.0, 2.0], [1.5, 2.5]), "refused")
    assert list(scorer.value_of({"B load": {"per_knob": 1, "joint": -1}}, refused)) == pytest.approx([0.10, 0.11])


def test_a_contrast_can_span_both_settings():
    runs = pd.concat([made([1.0, 2.0], [1.5, 2.6]), made([1.0, 1.0], [1.1, 1.2]).assign(setting="priced")])
    assert list(scorer.value_of(SPANNING, scorer.per_workload(runs, "J"))) == pytest.approx([0.3, 0.2])
    runs.loc[(runs.setting == "priced") & (runs.workload == "pop2001"), "J"] = math.nan
    got = scorer.decide({"measure": "J", "claim": "", "contrasts": [SPANNING]}, runs)
    assert (got["n"], got["left_out"]) == (1, 1)


@pytest.mark.parametrize("gain, more, alike", [(0.10, True, False), (0.0, False, True), (-0.10, False, False)])
def test_more_than_a_margin_and_within_it_are_different_claims(gain, more, alike):
    got = scorer.score(made(around(1.0), around(1.0 + gain, 1.0)), DESIGN)
    assert (got["more"]["supported"], got["alike"]["supported"]) == (more, alike)


def test_two_percent_worse_is_not_more_than_two_percent_worse():
    joint, noise = around(1.0), around(0.0, 1.0)
    got = scorer.score(made(joint, [1.02 * j + e for j, e in zip(joint, noise, strict=True)]), DESIGN)["more"]
    assert got["mean"] == pytest.approx(np.mean(noise)) and not got["supported"]


def test_an_equivalence_stands_on_the_weaker_of_its_two_sides():
    joint, per_knob = around(1.0), around(1.015, 1.0)
    got = scorer.score(made(joint, per_knob), DESIGN)["alike"]
    assert got["contrast"] == {"B load": {"joint": 1.02, "per_knob": -1}}       # 1.5% worse: the upper side is closer
    assert got["mean"] == pytest.approx(1.02 * np.mean(joint) - np.mean(per_knob))


def test_the_t_test_is_the_textbook_one():
    values = np.array([0.3, -0.1, 0.4, 0.2, 0.1])
    got = scorer.above_zero(values)
    t = values.mean() / (values.std(ddof=1) / math.sqrt(5))
    assert got["p"] == pytest.approx(scorer.stats.t.sf(t, 4))
    half = scorer.stats.t.ppf(0.975, 4) * values.std(ddof=1) / math.sqrt(5)
    assert (got["low"], got["high"]) == pytest.approx((values.mean() - half, values.mean() + half))


def test_a_contrast_reads_as_the_sum_it_is():
    assert scorer.in_words({"B load": {"per_knob": 1, "joint": -1.02}}, "J") == "J(per-knob) − 1.02 J(joint)"
    assert scorer.in_words({"B load": {"per_knob": 1, "joint": 1, "one_knob": -2}}, "J") == \
        "J(per-knob) + J(joint) − 2 J(one knob at a time)"
    assert scorer.in_words(SPANNING, "J") == \
        "`B load`: J(per-knob) − J(joint); `priced`: −2 J(per-knob) + 2 J(joint)"
    assert scorer.setting_of(DESIGN["tests"]["alike"]) == "`B load`"
    assert scorer.setting_of({"contrasts": [SPANNING]}) == "both"


def test_holms_correction_counts_every_listed_test():
    got = scorer.score(made(around(1.0), around(1.001, 1.0)), DESIGN)
    smallest = min(got.values(), key=lambda r: r["p"])
    assert smallest["p_holm"] == pytest.approx(min(1.0, 3 * smallest["p"]))
    assert all(r["p_holm"] >= r["p"] for r in got.values())


def test_a_failed_run_takes_its_workload_out_of_the_tests_that_need_it():
    runs = made(around(1.0), around(1.1, 1.0))
    runs.loc[(runs.arm == "per_knob") & (runs.workload == "pop2003"), ["J", "tier_none", "tenant_steps"]] = math.nan
    got = scorer.score(runs, DESIGN)
    assert {(r["n"], r["left_out"]) for r in got.values()} == {(39, 1)}
    runs.loc[runs.J.isna(), "error"] = "ValueError: made up"
    assert len(scorer.complete(runs)) == 2 * 39 and "pop2003" not in set(scorer.complete(runs).workload)


def test_a_test_with_nothing_to_go_on_is_not_supported():
    runs = made([1.0], [1.5])
    got = scorer.score(runs, DESIGN)["more"]
    assert math.isnan(got["p"]) and not got["supported"]


def test_the_scorer_refuses_other_runs_than_the_draws():
    jobs = campaign.jobs(MASTER, DESIGN, workloads(MASTER)[:2])
    runs = pd.DataFrame(jobs)
    scorer.check_coverage(runs, jobs)
    changed = copy.deepcopy(jobs)
    changed[0]["seed"] += 1
    for other in (runs.head(3), pd.concat([runs, runs.head(1)]), pd.DataFrame(changed)):
        with pytest.raises(SystemExit, match="not the ones"):
            scorer.check_coverage(other, jobs)
