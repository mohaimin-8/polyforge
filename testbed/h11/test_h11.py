"""H11's commands: the steps between the twin, GitHub's machines and the files."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import h11  # noqa: E402
import h11_plan  # noqa: E402
import seven_arms as sa  # noqa: E402

SETTINGS = {str(s): {**dict.fromkeys(sa.PLANNERS, [1.0]), **dict.fromkeys(("keda", "keda_vpa"), [1.0, 0.7, 0.0]),
                     "fixed": [1, 2.0]} for s in h11_plan.SIGMAS}
MACHINE = json.loads((h11_plan.CALIBRATION / "machine.json").read_text(encoding="utf-8"))
NODE = json.loads((h11_plan.CALIBRATION / "calibration.json").read_text(encoding="utf-8"))["node_cpu"]


@pytest.fixture
def ready(tmp_path, monkeypatch) -> tuple[Path, Path, list]:
    """(the plan's file, the machine's file, the runs that were made)"""
    plan, machine, made = tmp_path / "plan.json", tmp_path / "machine.json", []
    plan.write_text(json.dumps(h11_plan.plan("test", SETTINGS, 1, np.random.default_rng(1))), encoding="utf-8")
    machine.write_text(json.dumps(MACHINE), encoding="utf-8")

    def run(arm, setting, demand, plant, calibration):
        made.append((arm, tuple(setting), demand["seed"]))
        return {"arm": arm, "J": 0.1, "attainment": 0.9, "problems": []}
    monkeypatch.setattr(h11.h11_run, "run", run)
    monkeypatch.setattr(h11.hosted, "node_free", lambda: {"node_cpu": NODE})
    return plan, machine, made


def schedule(plan: Path, machine: Path, out: Path, number: int = 3) -> int:
    return h11.main(["schedule", "--plan", str(plan), "--number", str(number), "--machine", str(machine),
                     "--out", str(out)])


def test_a_schedule_runs_its_seven_arms_in_its_order_and_keeps_them(ready, tmp_path):
    plan, machine, made = ready
    assert schedule(plan, machine, tmp_path / "runs") == 0
    asked = json.loads(plan.read_text(encoding="utf-8"))["schedules"][3]
    assert [arm for arm, _, _ in made] == asked["order"] and {seed for _, _, seed in made} == {asked["seed"]}
    assert {arm: list(setting) for arm, setting, _ in made} == SETTINGS[f"{asked['sigma']:g}"]
    files = {p.name for p in (tmp_path / "runs" / "3").iterdir()}
    assert files == {"machine.json", *(f"{arm}.json" for arm in sa.ARMS)}


def test_the_other_kind_of_machine_a_slower_one_and_a_smaller_node_run_nothing(ready, tmp_path, monkeypatch, capsys):
    """The other kind hashes only 5% slower: its name gives it away."""
    plan, machine, made = ready
    other = {**MACHINE, "processor": {**MACHINE["processor"], "Model name": "Neoverse-V3"},
             "sha256_mb_s": {"alone": 1946.4, "each_of_3": 1945.9}}
    slow = {**MACHINE, "sha256_mb_s": {k: 0.94 * v for k, v in MACHINE["sha256_mb_s"].items()}}
    for name, facts, why in (("other", other, "the processor is a Neoverse-V3"), ("slow", slow, "MB/s")):
        machine.write_text(json.dumps(facts), encoding="utf-8")
        assert schedule(plan, machine, tmp_path / name) == 1 and not made and why in capsys.readouterr().out
    machine.write_text(json.dumps(MACHINE), encoding="utf-8")
    monkeypatch.setattr(h11.hosted, "node_free", lambda: {"node_cpu": NODE - 0.2})
    assert schedule(plan, machine, tmp_path / "small") == 1 and not made and "cores" in capsys.readouterr().out


def test_the_log_shows_no_result(ready, tmp_path, capsys):
    plan, machine, _ = ready
    schedule(plan, machine, tmp_path / "runs")
    said = capsys.readouterr().out
    assert said.count('"problems": []') == 7 and '"J"' not in said and "attainment" not in said


def test_a_run_that_is_no_measurement_ends_its_schedule(ready, tmp_path, monkeypatch):
    plan, machine, made = ready
    good = h11.h11_run.run

    def second_fails(arm, *rest):
        rec = good(arm, *rest)
        return {**rec, "problems": ["k6 ended with Failed"]} if len(made) == 2 else rec
    monkeypatch.setattr(h11.h11_run, "run", second_fails)
    assert schedule(plan, machine, tmp_path / "runs") == 1 and len(made) == 2


def test_the_numbers_for_the_workflow(ready, capsys):
    assert h11.main(["numbers", "--plan", str(ready[0])]) == 0
    assert json.loads(capsys.readouterr().out) == list(range(18))


def test_the_check_of_the_machinery_wants_every_arm_but_the_fixed_plan_to_move(ready, tmp_path, monkeypatch):
    _, machine, made = ready
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps(SETTINGS), encoding="utf-8")

    def smoke(arm: str) -> int:
        return h11.main(["smoke", "--arm", arm, "--settings", str(settings), "--machine", str(machine),
                         "--out", str(tmp_path / arm)])
    still = [[t, 1, 1, 2.0, 0] for t in range(0, 420, 5)]
    monkeypatch.setattr(h11.h11_run, "run", lambda arm, *_: {"arm": arm, "problems": [], "readings": still})
    assert smoke("fixed") == 0 and smoke("joint") == 1 and smoke("keda") == 1
    moved = [*still[:40], *([t, 3, 3, 3.0, 0] for t in range(200, 420, 5))]
    monkeypatch.setattr(h11.h11_run, "run", lambda arm, *_: {"arm": arm, "problems": [], "readings": moved})
    assert smoke("joint") == 0 and smoke("fixed") == 1


def test_the_check_of_the_machinery_runs_every_arm_twice(ready, tmp_path, monkeypatch):
    """What a run leaves behind shows only in the one after it."""
    _, machine, _ = ready
    settings, moved = tmp_path / "settings.json", [[0, 1, 1, 1.0, 0], [5, 2, 2, 2.0, 0]]
    settings.write_text(json.dumps(SETTINGS), encoding="utf-8")
    said = iter([[], ["the first decision came too early"]])
    monkeypatch.setattr(h11.h11_run, "run",
                        lambda arm, *_: {"arm": arm, "problems": next(said), "readings": moved})
    assert h11.main(["smoke", "--arm", "joint", "--settings", str(settings), "--machine", str(machine),
                     "--out", str(tmp_path / "out")]) == 1
    assert sorted(p.name for p in (tmp_path / "out").iterdir() if p.is_dir()) == ["first", "second"]


def test_tuning_on_many_machines_ends_in_one_file_of_settings(tmp_path, monkeypatch):
    few = [h11_plan.Job("fixed", setting, 0.2, "ramp", seed) for setting in ((1, 2.0), (3, 1.0)) for seed in (1, 2)]
    monkeypatch.setattr(h11_plan, "tuning_jobs", lambda plant: few)
    monkeypatch.setattr(h11_plan, "on_all_cores", lambda work, jobs: [work(j) for j in jobs])
    for shard in (0, 1):
        rows = tmp_path / f"rows-{shard}.csv.gz"
        assert h11.main(["tune", "--shard", str(shard), "--of", "2", "--out", str(rows)]) == 0
    assert h11.main(["choose", "--rows", str(tmp_path), "--out", str(tmp_path / "settings.json"),
                     "--kept", str(tmp_path / "kept" / "tuning.csv.gz")]) == 0
    rows = pd.read_csv(tmp_path / "kept" / "tuning.csv.gz")
    assert len(rows) == 4
    best = rows.groupby("setting")["J"].mean().idxmin()
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8")) == {
        "0.2": {"fixed": h11_plan.numbers_of(best)}}


def test_the_campaigns_plan_follows_from_the_draw_and_is_made_once(tmp_path, monkeypatch):
    settings, out = tmp_path / "settings.json", tmp_path / "main_plan.json"
    settings.write_text(json.dumps(SETTINGS), encoding="utf-8")
    monkeypatch.setattr(h11.small_draw, "load", lambda protocol, draw: {"master_seed": "ab" * 32})
    ask = ["main-plan", "--settings", str(settings), "--draw", str(tmp_path / "draw.json"), "--copies", "3",
           "--out", str(out)]
    assert h11.main(ask) == 0
    made = json.loads(out.read_text(encoding="utf-8"))
    rng = np.random.default_rng(h11.small_draw.seed_of("ab" * 32, "H11 schedules"))
    assert made["schedules"] == h11_plan.plan("", SETTINGS, 3, rng)["schedules"] and len(made["schedules"]) == 54
    with pytest.raises(SystemExit, match="once"):
        h11.main(ask)


def test_the_pilots_plan_and_what_the_twins_expect_of_it(tmp_path, monkeypatch):
    settings, plan, said = tmp_path / "settings.json", tmp_path / "pilot.json", tmp_path / "expected.csv"
    settings.write_text(json.dumps(SETTINGS), encoding="utf-8")
    assert h11.main(["pilot-plan", "--settings", str(settings), "--out", str(plan)]) == 0
    made = json.loads(plan.read_text(encoding="utf-8"))
    assert len(made["schedules"]) == 18 and made["settings"] == SETTINGS
    plan.write_text(json.dumps({**made, "schedules": made["schedules"][:1]}), encoding="utf-8")
    monkeypatch.setattr(h11_plan, "on_all_cores", lambda work, jobs: [work(j) for j in jobs])
    assert h11.main(["predict", "--plan", str(plan), "--out", str(said)]) == 0
    assert list(pd.read_csv(said)["arm"]) == list(sa.ARMS)
