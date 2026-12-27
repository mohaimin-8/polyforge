"""H10's tuning and campaign: WP9's protocol and H9's rows, on the plant with memory."""

from __future__ import annotations

import dataclasses
import json
import math
import sys
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis"), str(HERE.parent / "plant2")]
import exploratory_knobs as knobs  # noqa: E402
import load_campaign as h9  # noqa: E402
import memory_campaign as campaign  # noqa: E402
import memory_design  # noqa: E402
import memory_tuning as tuning  # noqa: E402

MASTER = "ab" * 32
STEPS = 25
DESIGN = {"settings": {"B load": {"plant": "B", "load": 16.0, "arms": {
    "joint": tuning.configurations("joint")[3], "rules": tuning.configurations("rules")[3], campaign.STATIC: {}}}}}


@pytest.fixture
def short_runs(monkeypatch):
    whole = knobs.run_of
    monkeypatch.setattr(knobs, "run_of", lambda *a: dataclasses.replace(whole(*a), steps=STEPS))


# --- Tuning -----------------------------------------------------------------

def test_the_tuning_runs_are_wp9s_grid_in_both_settings_and_the_shards_split_it():
    jobs = tuning.jobs()
    assert len(jobs) == len(set(jobs)) == 2 * (5 + 3) * 64 * 120
    assert {j.workload for j in jobs} == set(knobs.protocol.pick_workloads("tuning"))
    assert sorted(j for i in range(7) for j in jobs[i::7]) == sorted(jobs)
    assert [tuning.SETTINGS[s].load for s in ("B own", "B load")] == [1.0, 16.0]


def test_the_configurations_are_wp9s_draws_with_the_defaults_first():
    for arm in knobs.arms.TUNED:
        assert tuning.configurations(arm) == knobs.arms.sample_configs(arm, 64, knobs.tune.DEFAULT_SEED)
        assert tuning.configurations(arm)[0] == knobs.arms.defaults(knobs.arms.space(arm))
    for arm, base in tuning.memory_planner.ARMS.items():
        assert tuning.configurations(arm) == tuning.configurations(base)


def test_a_tuning_run_is_scored_on_the_plant_with_memory(short_runs):
    job = tuning.Job("B load", "joint", 3, "pop002")
    remembered = tuning.run(job)
    registered = knobs.run(knobs.Job("B load", "tuning", "joint", 3, "pop002"))
    assert remembered["error"] == "" and remembered["J"] > 0
    assert remembered["J"] != pytest.approx(registered["J"], abs=1e-9)
    failed = tuning.run(job._replace(workload="no such one"))
    assert math.isnan(failed["J"]) and failed["error"]


def test_a_planner_that_remembers_is_tuned_like_the_others(short_runs):
    job = tuning.Job("B load", "joint_memory", 3, "pop002")
    ours, wp9 = tuning.run(job), tuning.run(job._replace(arm="joint"))
    assert ours["error"] == "" and ours["J"] > 0 and ours["J"] != wp9["J"]


def rows_of(scores: dict[tuple[str, int], float]) -> pd.DataFrame:
    workloads = knobs.protocol.pick_workloads("tuning")[:4]
    return pd.DataFrame([{"setting": s, "arm": arm, "config": c, "workload": w, "J": j, "error": ""}
                         for s in tuning.SETTINGS for (arm, c), j in scores.items() for w in workloads])


def test_the_lowest_mean_is_chosen_and_a_configuration_that_failed_once_is_out():
    rows = rows_of({("joint", 0): 1.0, ("joint", 1): 0.8, ("joint", 2): 0.9, ("rules", 0): 2.0, ("rules", 5): 1.5})
    chosen = tuning.choices(rows)
    assert {arm: pick["config"] for arm, pick in chosen["B own"].items()} == {"joint": 1, "rules": 5}
    assert chosen["B own"]["rules"]["params"] == tuning.configurations("rules")[5]
    hit = (rows.arm == "joint") & (rows.config == 1) & (rows.setting == "B load")
    rows.loc[rows.index[hit][0], "J"] = math.nan
    chosen = tuning.choices(rows)
    assert chosen["B load"]["joint"]["config"] == 2 and chosen["B own"]["joint"]["config"] == 1


def test_shards_that_lack_a_run_are_refused(tmp_path):
    knobs.write_csv(rows_of({("joint", 0): 1.0}), tmp_path / "0.csv.gz")
    with pytest.raises(SystemExit, match="every tuning run exactly once"):
        tuning.merged([tmp_path])


def test_the_rows_may_lie_in_files_and_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(tuning, "jobs", lambda: [tuning.Job(*k) for k in rows[tuning.KEYS].itertuples(index=False)])
    rows = rows_of({("joint", 0): 1.0, ("rules", 0): 2.0})
    (tmp_path / "shards" / "7").mkdir(parents=True)
    knobs.write_csv(rows[rows.arm == "joint"], tmp_path / "shards" / "7" / "rows.csv.gz")
    knobs.write_csv(rows[rows.arm == "rules"], tmp_path / "tuning.csv.gz")
    assert len(tuning.merged([tmp_path / "shards", tmp_path / "tuning.csv.gz"])) == len(rows)


# --- The design -------------------------------------------------------------

def test_the_design_holds_the_configurations_that_the_tuning_chose():
    rows = pd.read_csv(campaign.OUT / tuning.TUNING, float_precision="round_trip").fillna({"error": ""})
    tuned = [arm for arm in tuning.ARMS if arm in set(rows.arm)]
    assert len(rows) == len(tuning.jobs(tuned)) and (rows.error == "").all()
    assert set(tuning.missing(campaign.OUT / tuning.TUNING)) == set(tuning.jobs()) - set(tuning.jobs(tuned))
    chosen, design = tuning.choices(rows), campaign.load_design()
    kept = json.loads((campaign.OUT / "choices.json").read_text(encoding="utf-8"))
    assert {s: {a: pick["config"] for a, pick in arms.items()} for s, arms in chosen.items()} == \
        {s: {a: pick["config"] for a, pick in arms.items()} for s, arms in kept.items()}
    assert tuned == list(tuning.ARMS) and design == memory_design.design(kept)
    for setting, of in design["settings"].items():
        assert of["load"] == tuning.SETTINGS[setting].load
        for arm, params in of["arms"].items():
            assert params == ({} if arm == campaign.STATIC else kept[setting][arm.split("@")[0]]["params"])


def test_only_the_loaded_setting_has_planners_with_a_wrong_belief():
    own, load = (set(of["arms"]) for of in campaign.load_design()["settings"].values())
    assert own == {*memory_design.CONTROLLERS, campaign.STATIC}
    assert load - own == set(memory_design.MISTAKEN) and len(load) == 9 + 2 * 5


def test_a_claim_of_sameness_needs_both_sides():
    low, high = memory_design.within("B own", "rules", "joint")
    for j, inside in ((0.97, False), (0.99, True), (1.01, True), (1.03, False)):
        sums = [sum(w * {"rules": j, "joint": 1.0}[arm] for arm, w in c["B own"].items()) for c in (low, high)]
        assert (min(sums) > 0) == inside


# --- The campaign -----------------------------------------------------------

def test_the_workloads_are_new_and_follow_from_the_master():
    drawn = campaign.draw_workloads(MASTER, 3)
    assert [w["workload"] for w in drawn] == ["pop3000", "pop3001", "pop3002"]
    assert [w["tenants"] for w in drawn] == [w["tenants"] for w in h9.draw_workloads(MASTER, 3)]
    known = {w["workload"] for w in h9.draw_workloads(MASTER, 3)}
    assert not known & {w["workload"] for w in drawn}


def test_every_arm_and_the_fixed_plan_see_the_same_demand_of_a_workload():
    jobs = h9.jobs(MASTER, DESIGN, campaign.draw_workloads(MASTER, 3))
    assert {j["arm"] for j in jobs} == {"joint", "rules", campaign.STATIC}
    assert (pd.DataFrame(jobs).groupby("workload").seed.nunique() == 1).all()


def test_a_run_has_h9s_columns_and_costs_but_remembers(short_runs):
    job = {"setting": "B load", "arm": "rules", "workload": "pop002", "seed": 7}
    remembered, registered = campaign.run(job, DESIGN), h9.run(job, DESIGN)
    assert remembered.keys() == registered.keys()
    assert remembered["mean_violation"] != pytest.approx(registered["mean_violation"], abs=1e-9)
    assert remembered["error"] == ""


def test_the_fixed_plan_has_a_j_of_its_own(short_runs):
    row = campaign.run({"setting": "B load", "arm": campaign.STATIC, "workload": "pop002", "seed": 7}, DESIGN)
    assert set(row) == {"setting", "arm", "workload", "seed", "J", "error"} and 0 < row["J"] < 5


def test_a_run_that_raises_is_kept_with_its_error():
    for arm in ("joint", campaign.STATIC):
        row = campaign.run_or_error({"setting": "B load", "arm": arm, "workload": "no such one", "seed": 1}, DESIGN)
        assert math.isnan(row["J"]) and row["error"]


def test_the_campaign_runs_once_and_a_rehearsal_needs_a_folder(tmp_path):
    (tmp_path / h9.RUNS).write_bytes(b"")
    with pytest.raises(SystemExit, match="runs once"):
        campaign.execute(MASTER, DESIGN, 1, tmp_path, 1)
    for argv in (["--rehearsal"], ["--out", str(tmp_path)]):
        with pytest.raises(SystemExit):
            campaign.main(argv)


def written(folder, jobs):
    rows = [{**j, "J": 0.1 + k / 3, "error": "" if k else "ValueError: no"} for k, j in enumerate(jobs)]
    folder.mkdir(parents=True)
    h9.knobs.write_csv(pd.DataFrame(rows), folder / h9.RUNS)


def test_the_parts_put_together_are_every_run_once_in_the_order_of_one_go(tmp_path):
    workloads = campaign.draw_workloads(MASTER, 3)
    jobs = h9.jobs(MASTER, DESIGN, workloads)
    for i in range(4):
        written(tmp_path / "parts" / str(i), campaign.part_of(jobs, f"{i}/4"))
    rows = campaign.join(tmp_path / "parts", jobs, tmp_path / "out", workloads)
    assert rows[["setting", "arm", "workload", "seed"]].to_dict("records") == jobs
    assert (rows.error != "").sum() == 4 and (tmp_path / "out" / h9.POPULATION).exists()
    for kept in (jobs[1:], [*jobs, jobs[0]], [{**j, "seed": 1} for j in jobs]):
        with pytest.raises(SystemExit, match="exactly once"):
            campaign.joined(sorted((tmp_path / "parts").glob("**/*.csv.gz")), kept)
    with pytest.raises(SystemExit, match="no part"):
        campaign.part_of(jobs, "4/4")
