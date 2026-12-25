"""PREREG_REFUSAL.md: the runs it asks for, and its scoring on made-up runs."""

from __future__ import annotations

import sys
from collections import Counter
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis_refusal as scorer  # noqa: E402
import refusal_campaign as campaign  # noqa: E402

RUNS = {"M": 180, "R": 180, "L": 180, "O": 60}              # per arm and plant
MASTER = "5e" * 32                                          # made up: no protocol, no round
DRAW = {"round": 1000, "round_due_utc": "2023-08-23T15:52:24Z", "t0": "2023-08-23T15:22:24Z", "commit": "a" * 40,
        "master_seed": MASTER}
REFUSED_WORK = {"light": 0.05, "full": None}
# Made-up J_L per cell: joint search gains 0.6 where refusals are light, 0.05 where they are not and
# 0.02 with the controller that keeps its replicas; one round gives back 5/6 of it, or nothing.
MADE_UP = {("light", campaign.JOINT): 1.0, ("light", campaign.SEPARATE): 1.6,
           ("light", campaign.REPLICAS_FIRST): 1.1, ("light", campaign.TIER_FIRST): 1.6,
           ("light", campaign.KEEPER_JOINT): 1.2, ("light", campaign.KEEPER_SEPARATE): 1.22,
           ("full", campaign.JOINT): 1.3, ("full", campaign.SEPARATE): 1.35}


@pytest.mark.parametrize("key", list(campaign.EXPERIMENTS))
def test_every_arm_runs_on_every_design_point_and_seed(key):
    jobs = campaign.jobs(campaign.EXPERIMENTS[key], MASTER)
    assert Counter((job.plant, job.run.system) for job in jobs) == dict.fromkeys(scorer.CELLS, RUNS[key])
    assert len(jobs) == scorer.EXPECTED[key]
    drawn = {cell: {(j.run.workload, j.run.tenant_mix, j.run.cluster_size, j.run.rep, j.run.seed)
                    for j in jobs if (j.plant, j.run.system) == cell} for cell in scorer.CELLS}
    assert len(set(map(frozenset, drawn.values()))) == 1                    # shared demand
    assert {(j.plant, dict(j.run.model_form).get("wu_tier_none")) for j in jobs} == set(REFUSED_WORK.items())
    assert not any("crud" in j.run.workload for j in jobs) and all(j.run.steps == 120 for j in jobs)


def test_the_runs_differ_from_levels_only_in_name_arm_and_seed():
    for key, theirs in (("M", "matrix_level"), ("R", "matrix_level_mono"), ("L", "matrix_level_lag"),
                        ("O", "matrix_level_heldout")):
        spec = campaign.tool.hconfig.load(campaign.tool.EVAL / "experiments" / f"{theirs}.yaml")
        level = {(r.workload, r.tenant_mix, r.cluster_size, r.rep): r for r in campaign.tool.hconfig.expand(spec)
                 if r.system == campaign.JOINT and "crud" not in r.workload}
        ours = {(j.run.workload, j.run.tenant_mix, j.run.cluster_size, j.run.rep): j.run
                for j in campaign.jobs(campaign.EXPERIMENTS[key], MASTER)
                if (j.plant, j.run.system) == ("full", campaign.JOINT)}
        assert ours.keys() == level.keys()
        for cell, run in ours.items():
            assert run.seed != level[cell].seed
            assert run.model_form == level[cell].model_form and run.transition_costs == level[cell].transition_costs


def test_another_round_gives_every_run_another_seed():
    here, there = ([job.run.seed for experiment in campaign.EXPERIMENTS.values()
                    for job in campaign.jobs(experiment, master)] for master in (MASTER, "a5" * 32))
    assert len(set(here)) == 600 and len(here) == 4800        # one per design point and repetition
    assert not set(here) & set(there)


def test_the_protocol_names_the_files_it_freezes():
    text = campaign.PROTOCOL.read_text(encoding="utf-8")
    assert b"\r" not in campaign.PROTOCOL.read_bytes()
    assert all(f"`{name}`" in text for name in campaign.EXPERIMENTS.values())
    assert "refusal_campaign.py" in text and "analysis_refusal.py" in text and campaign.DRAW.name in text


def made_up_run(cell: tuple[str, str], point: tuple[str, str, str], rep: int, score: float) -> dict:
    """One run whose J_L is `score`: 100 steps, so 800 tenant-steps at $0.01 each, and no shed request."""
    (plant, system), (workload, mix, size) = cell, point
    return {"plant": plant, "system": system, "workload": workload, "tenant_mix": mix, "cluster_size": size,
            "rep": rep, "seed": 7, "total_cost_usd": 8 * score, "mean_violation": 0.0, "mean_jain": 1.0,
            "shed_request_share": 0.0, "cost_per_served_request": 0.001, "steps": 100, "tenant_steps": 800,
            "refused_steps": 100, "refusals": 20, "joint_refuses_too": 40, "begun": 20, "clash": 30,
            "no_knob_alone": 10, "begun_adding_replicas": 19, "clash_dropping_replicas": 30}


@pytest.fixture(scope="module")
def frames() -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(1)
    points = list(product(("agentic", "chat", "mixed"), ("a", "b", "c", "d"), ("small", "medium", "large")))
    noise = {(cell, point): rng.normal(0, 0.02) for cell in scorer.CELLS for point in points}
    rows = [made_up_run(cell, point, rep, MADE_UP[cell] + noise[cell, point])
            for cell in scorer.CELLS for point in points for rep in range(scorer.REPS)]
    return {key: pd.DataFrame(rows) for key in scorer.SETS}


def test_the_family_holds_five_claims_on_each_of_four_sets_of_runs():
    assert len(scorer.TESTS) == 20 and list(scorer.TESTS)[:6] == [*(f"RO-M{i}" for i in range(1, 6)), "RO-R1"]
    for _, weights in scorer.CONTRASTS.values():
        assert sum(weights.values()) == 0 and set(weights) <= set(scorer.CELLS)


@pytest.mark.parametrize("number, expected", [(1, -0.6), (2, -0.55), (3, -0.58), (4, -0.2), (5, -0.5)])
def test_a_contrast_is_the_difference_its_claim_names(frames, number, expected):
    values = scorer.contrast(scorer.by_point(frames["M"]), scorer.CONTRASTS[number][1])
    assert len(values) == 36 and values.mean() == pytest.approx(expected, abs=0.02)


def test_true_claims_pass_and_false_ones_do_not(frames):
    points = {key: scorer.by_point(df) for key, df in frames.items()}
    assert all(r["pass"] for r in scorer.verdicts(points).values())
    joint, separate, first = (("light", a) for a in (campaign.JOINT, campaign.SEPARATE, campaign.REPLICAS_FIRST))
    no_gain = {key: table.copy() for key, table in points.items()}
    for table in no_gain.values():
        table[joint], table[first] = table[separate] - np.linspace(0, 0.002, len(table)), table[separate]
    assert not any(r["pass"] for t, r in scorer.verdicts(no_gain).items() if t[-1] in "34")


def test_a_design_point_without_all_its_runs_is_left_out(frames):
    df = frames["M"]
    lost = df.drop(df[(df.plant == "full") & (df.system == campaign.JOINT) & (df.workload == "chat")].index[:1])
    assert len(scorer.by_point(df)) == 36 and len(scorer.by_point(lost)) == 35


def test_the_record_states_every_test_once_and_the_share_given_back(frames):
    text = scorer.build(frames, DRAW)
    assert all(text.count(f"| **{t}** |") == 1 for t in scorer.TESTS)
    assert text.count("Validity: 1,440 runs") == 4
    assert "Seeds: drand round 1,000, due 2023-08-23T15:52:24Z" in text
    assert "does not follow from it: 5760." in text             # made-up runs, every seed of them wrong
    worth = next(line for line in text.splitlines() if line.startswith("| main matrix | -"))
    assert [int(share) for share in worth.replace("%", "").split(" | ")[4].split()] == pytest.approx([83], abs=3)
    assert "| 60.0% | 95.0% of 3,600 | 100.0% of 5,400 | 10.0% |" in text      # of 18,000 refused steps


def test_no_run_gives_no_verdict(monkeypatch, tmp_path):
    monkeypatch.setattr(campaign, "csv_of", lambda experiment: tmp_path / experiment)
    monkeypatch.setattr(scorer, "record_path", lambda name: tmp_path / name)
    assert scorer.main() == 0
    assert "No campaign has run" in (tmp_path / scorer.RECORD).read_text(encoding="utf-8")
