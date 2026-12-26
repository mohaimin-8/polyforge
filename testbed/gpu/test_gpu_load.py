"""The GPU machine's load program, with a model server that only sleeps."""

from __future__ import annotations

import asyncio
import csv
import gzip
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gpu_load as bench  # noqa: E402


def sleeper(seconds: float, peak: list[int] | None = None):
    now = [0]

    async def send(replica: int, prompt: str) -> tuple[int, int]:
        now[0] += 1
        if peak is not None:
            peak.append(now[0])
        try:
            await asyncio.sleep(seconds)
        finally:
            now[0] -= 1
        if prompt == "bad":
            raise RuntimeError("HTTP 500: no")
        return len(prompt), 48
    return send


def test_every_replica_is_measured_alone_and_every_level_at_the_first():
    names = [x.name for x in bench.loops(bench.MODELS["mid"])]
    assert names == ["warm", "alone_first_0", "alone_first_1", *(f"level_{k}" for k in bench.LEVELS),
                     "both_8", "both_64", "alone_last_0"]
    plan = {x.name: x.workers for x in bench.loops(bench.MODELS["mid"])}
    assert plan["alone_first_1"] == (0, 1) and plan["level_96"] == (96, 0) and plan["both_8"] == (8, 8)
    assert all(len(x.workers) == 1 for x in bench.loops(bench.MODELS["large"]))
    assert max(bench.LEVELS) > bench.SLOTS                      # one level has requests waiting


def test_the_replicas_have_gpus_of_their_own():
    mid, large = bench.MODELS["mid"], bench.MODELS["large"]
    assert [bench.gpus_of(mid, r) for r in range(mid.replicas)] == ["0", "1"]
    assert bench.gpus_of(large, 0) == "0,1"
    command = bench.server_command(large, 8101)
    assert command[command.index("--tensor-parallel-size") + 1] == "2"
    assert command[command.index("--revision") + 1] == large.revision


def test_prompts_keep_their_context_and_the_long_ones_are_left_out():
    lines = [json.dumps({"instruction": f"q{i}", "context": c}) for i, c in enumerate(["", "c", "x" * 4000, ""])]
    texts = bench.usable_prompts(lines)
    assert sorted(texts) == ["q0", "q1\n\nc", "q3"] and texts == bench.usable_prompts(lines)


def test_the_loops_never_run_out_of_prompts():
    few = bench.loop_prompts(["a", "b"])
    assert [next(few) for _ in range(3)] == [(0, "a"), (1, "b"), (0, "a")]
    many = bench.loop_prompts(["p"] * (bench.CALIBRATION_PROMPTS + 5))
    assert [next(many)[0] for _ in range(bench.CALIBRATION_PROMPTS + 1)][-1] == 0      # the cells' prompts stay unused


def test_a_loop_keeps_its_number_of_requests_in_flight_and_stops():
    peak: list[int] = []
    prompts = iter(enumerate(["p"] * 10_000))
    loop = bench.Loop("level_3", (3, 0), seconds=0.3)
    rows = asyncio.run(bench.run_loop(loop, prompts, bench.Pool(2, 1), sleeper(0.02, peak)))
    assert max(peak) == 3 and len(rows) >= 15 and {r["replica"] for r in rows} == {0}
    alone = bench.single_requests("alone_first", 1, 2)
    rows = asyncio.run(bench.run_loop(alone, prompts, bench.Pool(2, 1), sleeper(0.001)))
    assert len(rows) == bench.ALONE_N and {(r["replica"], r["ahead"]) for r in rows} == {(1, 0)}


def test_a_cell_sends_on_time_whatever_has_come_back_and_keeps_failures():
    times = [0.0, 0.01, 0.02, 0.2]
    rows = asyncio.run(bench.run_cell("cell00", times, [0, 1, 1, 0], ["ok", "bad"], 2, bench.Pool(2, 1), sleeper(0.1)))
    assert [float(r["due_s"]) for r in rows] == times
    assert all(0 <= float(r["start_s"]) - float(r["due_s"]) < 0.05 for r in rows)
    assert [bool(r["error"]) for r in rows] == [False, True, True, False]
    with pytest.raises(ValueError):
        asyncio.run(bench.run_cell("cell00", times, [0], ["ok"], 1, bench.Pool(1, 1), sleeper(0.0)))


def test_the_pick_is_the_proxys_two_random_choices():
    pool = bench.Pool(2, 3)
    pool.held = [5, 0]
    picks = [pool.pick(2) for _ in range(4000)]
    assert 0.22 < picks.count(0) / 4000 < 0.28                  # only when both draws fall on it
    assert {pool.pick(1) for _ in range(50)} == {0}


def test_a_request_that_takes_too_long_is_a_row_with_an_error(monkeypatch):
    monkeypatch.setattr(bench, "TIMEOUT_S", 0.02)
    rows = asyncio.run(bench.run_cell("c", [0.0], [0], ["ok"], 1, bench.Pool(1, 1), sleeper(1.0)))
    assert rows[0]["error"].startswith("TimeoutError") and bench.Pool(1, 1).held == [0]


def test_the_rows_are_written_as_a_table(tmp_path):
    rows = asyncio.run(bench.run_cell("c", [0.0], [0], ["ok"], 1, bench.Pool(1, 1), sleeper(0.0)))
    bench.write_rows(tmp_path / "c.csv.gz", rows)
    with gzip.open(tmp_path / "c.csv.gz", "rt", encoding="utf-8") as f:
        back = list(csv.DictReader(f))
    assert tuple(back[0]) == bench.FIELDS and back[0]["answer_tokens"] == "48"
    assert "1 requests, 0 failed" in bench.summary(rows, 1.0)
