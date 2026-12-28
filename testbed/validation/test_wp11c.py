"""WP11c's chain: what follows from the draw, what has to be redone, what is kept, and what it refuses."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wp11c  # noqa: E402


def write_run(raw: Path, cell: int, run: int, **facts) -> Path:
    folder = raw / f"cell{cell:02d}" / f"run{run}"
    folder.mkdir(parents=True)
    done = {"complete": True, "valid": True, "ac_power": True, "ac_power_end": True, **facts}
    (folder / "run.json").write_text(json.dumps(done), encoding="utf-8")
    (folder / "k6-samples.csv.gz").write_bytes(b"x")
    (folder / "k6.log").write_text("progress", encoding="utf-8")
    return folder


def test_the_seeds_follow_from_the_master_alone_and_differ():
    a, b = wp11c.derived_seeds("ab" * 32), wp11c.derived_seeds("cd" * 32)
    assert a == wp11c.derived_seeds("ab" * 32) and set(a) == {"cells", "schedules"}
    assert len({*a.values(), *b.values()}) == 4 and all(0 <= s < 2 ** 31 - 1 for s in a.values())


def test_every_step_reads_what_an_earlier_one_or_the_calibration_wrote():
    cells, schedules, tokens, queue, old = wp11c.prepare_steps({"cells": 11, "schedules": 22})
    assert cells[1:4] == ["cells.py", "--seed", "11"]
    assert schedules[schedules.index("--seed") + 1] == "22" and "50000" in schedules
    assert schedules[schedules.index("--curves") + 1] == str(wp11c.CALIBRATION)
    assert schedules[schedules.index("--prompt-stride") + 1] == "1000"
    for option in ("--schedules", "--inputs"):
        assert tokens[tokens.index(option) + 1] == schedules[schedules.index(option.replace("schedules", "out")) + 1]
    assert queue[queue.index("--tokens") + 1] == tokens[tokens.index("--out") + 1] == str(wp11c.TOKENS)
    for step in (queue, old):
        assert step[step.index("--parameters") + 1] == str(wp11c.CALIBRATION / "parameters.json")
    for step in (schedules, queue, old):
        assert str(wp11c.CELLS) in step and str(wp11c.INPUTS) in step
    assert old[1] == "predict_old.py" and (HERE / old[1]).exists()


def test_every_cell_runs_with_the_clock_held():
    assert "--hold-clock" in wp11c.cells_step() and wp11c.cells_step()[1] == "run_cells.py"


def test_only_runs_that_are_no_measurement_are_redone(tmp_path):
    write_run(tmp_path, 0, 0)
    write_run(tmp_path, 1, 0, valid=False)
    write_run(tmp_path, 2, 0, ac_power_end=False)
    assert wp11c.to_redo(tmp_path, [(0, 0), (1, 0), (2, 0), (3, 0)]) == [(1, 0), (2, 0), (3, 0)]


def test_every_run_is_kept_without_the_progress_log(tmp_path):
    raw, kept = tmp_path / "raw", tmp_path / "kept"
    write_run(raw, 0, 0)
    write_run(raw, 1, 2).rename(raw / "cell01" / "moved")
    (raw / "cell01" / "replaced").mkdir()
    (raw / "cell01" / "moved").rename(raw / "cell01" / "replaced" / "run2.1")
    assert wp11c.keep_runs(raw, kept) == 2
    assert sorted(x.name for x in (kept / "cell00" / "run0").iterdir()) == ["k6-samples.csv.gz", "run.json"]
    assert (kept / "cell01" / "replaced" / "run2.1" / "run.json").exists()


def test_a_draw_with_another_t0_than_the_stamps_is_refused(monkeypatch):
    hour = datetime(2026, 12, 26, 19, tzinfo=timezone.utc)
    monkeypatch.setattr(wp11c.timestamps, "verify", lambda path, folder: {"a": hour, "b": hour.replace(minute=5)})
    monkeypatch.setattr(wp11c.small_draw, "load", lambda path, draw: {"t0": "2026-12-26T19:05:00Z", "master_seed": "m"})
    assert wp11c.check_draw()["master_seed"] == "m"
    monkeypatch.setattr(wp11c.small_draw, "load", lambda path, draw: {"t0": "2026-12-26T19:00:00Z"})
    with pytest.raises(SystemExit, match="the stamps say 2026-12-26T19:05:00Z"):
        wp11c.check_draw()


def test_a_step_that_fails_stops_the_chain(monkeypatch):
    ran = []
    monkeypatch.setattr(wp11c.subprocess, "call", lambda step, cwd: ran.append(step[1]) or int(step[1] == "b.py"))
    with pytest.raises(SystemExit, match="b.py stopped with exit code 1"):
        wp11c.execute([wp11c.tool(x) for x in ("a.py", "b.py", "c.py")])
    assert ran == ["a.py", "b.py"]


@pytest.mark.parametrize("mid, runs", [(0.96, True), (0.94, False), (1.06, False), (float("nan"), False)])
def test_no_cell_runs_on_a_laptop_of_another_speed(monkeypatch, tmp_path, mid, runs):
    (tmp_path / "meta.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(wp11c.score_queue, "alone_speeds",
                        lambda calibration, after: {"small": {"after": 1.01}, "mid": {"after": mid}})
    if runs:
        wp11c.check_speed(tmp_path)
    else:
        with pytest.raises(SystemExit, match="mid"):
            wp11c.check_speed(tmp_path)
