"""The GPU machine's load program, with a model server that only sleeps."""

from __future__ import annotations

import asyncio
import csv
import gzip
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gpu_load as bench  # noqa: E402

OK, BAD = bench.Prompt("ok", 12, 48), bench.Prompt("bad", 12, 48)


def sleeper(seconds: float, peak: list[int] | None = None):
    now = [0]

    async def send(replica: int, prompt: bench.Prompt, seen: bench.Seen | None = None) -> tuple[int, int]:
        now[0] += 1
        if peak is not None:
            peak.append(now[0])
        try:
            await asyncio.sleep(seconds)
        finally:
            now[0] -= 1
        if prompt is BAD:
            raise RuntimeError("HTTP 500: no")
        if seen:
            seen(prompt.write)
        return prompt.read, prompt.write
    return send


def test_every_replica_is_measured_alone_and_every_level_twice_in_an_order_of_its_own():
    plan = bench.loops(bench.MODELS["mid"])
    names, workers = [x.name for x in plan], {x.name: x.workers for x in plan}
    assert names[:4] == ["warm", "warm_alone", "alone_first_0", "alone_first_1"]
    assert names[-2:] == ["alone_last_0", "alone_last_1"] and len(names) == len(set(names))
    busy = [f"level_{k}" for k in bench.LEVELS] + ["both_8", "both_64"]
    turns = [[x.removesuffix(f"_{t}") for x in names[4:-2] if x.endswith(f"_{t}")] for t in range(bench.TURNS)]
    assert names[4:-2] == [f"{x}_{t}" for t, own in enumerate(turns) for x in own]
    assert all(sorted(own) == sorted(busy) for own in turns) and turns[0] != turns[1]
    assert workers["alone_first_1"] == (0, 1) and workers["level_96_0"] == (96, 0) and workers["both_8_1"] == (8, 8)
    assert [x.name for x in bench.loops(bench.MODELS["mid"])] == names
    assert all(len(x.workers) == 1 for x in bench.loops(bench.MODELS["large"]))
    assert max(bench.LEVELS) > bench.SLOTS                      # one level has requests waiting


def test_the_replicas_have_gpus_of_their_own():
    mid, large = bench.MODELS["mid"], bench.MODELS["large"]
    assert [bench.gpus_of(mid, r) for r in range(mid.replicas)] == ["0", "1"]
    assert bench.gpus_of(large, 0) == "0,1"
    command = bench.server_command(large, 8101)
    assert command[command.index("--tensor-parallel-size") + 1] == "2"
    assert command[command.index("--revision") + 1] == large.revision


def test_a_setting_changes_nothing_but_its_own_flags():
    plain, eager = (bench.server_command(bench.MODELS["mid"], 8101, e) for e in ("fallback", "fallback-eager"))
    assert eager == [*plain, "--enforce-eager"] and bench.ENGINE in bench.ENGINES
    assert [x.workers for x in bench.probe_loops(bench.MODELS["mid"])] == [
        (16, 16), (1, 1), (1, 0), (8, 0), (64, 0), (64, 64)]


def test_a_setting_that_does_not_start_is_a_result(monkeypatch, tmp_path):
    class Refuses:
        def __init__(self, tier, out, engine):
            self.model, self.engine = bench.MODELS[tier], engine

        def __enter__(self):
            if self.engine != "fallback":
                raise RuntimeError("mid replica 0 exited with 1")
            return self

        def __exit__(self, *_):
            return None
    monkeypatch.setattr(bench, "Servers", Refuses)
    monkeypatch.setattr(bench, "measure_loops", lambda servers, plan, prompts: {"loops": len(plan)})
    record = bench.do_probe([OK], tmp_path)
    assert record["fallback"] == {"loops": 6} and list(record) == list(bench.ENGINES)
    assert record["xformers"] == {"failed": "mid replica 0 exited with 1"}


def words(text: str, chat: bool) -> int:
    return len(text.split()) + (20 if chat else 0)


def test_prompts_have_their_context_and_lengths_and_the_long_ones_are_left_out():
    lines = [json.dumps({"instruction": f"q{i}", "context": c, "response": r})
             for i, (c, r) in enumerate([("", "a b"), ("c", "w " * 50), ("x " * 2000, "a"), ("", "w " * 900)])]
    prompts = bench.usable_prompts(lines, words)
    assert sorted((p.text, p.read, p.write) for p in prompts) == [
        ("q0", 21, bench.MIN_ANSWER), ("q1\n\nc", 22, 50), ("q3", 21, bench.MAX_ANSWER)]
    assert prompts == bench.usable_prompts(lines, words)


def test_the_lengths_are_written_with_the_prompts_numbers(tmp_path):
    bench.write_lengths(tmp_path / "l.csv.gz", [OK, bench.Prompt("x", 30, 9)])
    with gzip.open(tmp_path / "l.csv.gz", "rt", encoding="utf-8") as f:
        assert list(csv.reader(f)) == [["prompt", "read", "write"], ["0", "12", "48"], ["1", "30", "9"]]


def test_the_loops_never_run_out_of_prompts():
    few = bench.loop_prompts([OK, BAD])
    assert [next(few) for _ in range(3)] == [(0, OK), (1, BAD), (0, OK)]
    many = bench.loop_prompts([OK] * (bench.CALIBRATION_PROMPTS + 5))
    assert [next(many)[0] for _ in range(bench.CALIBRATION_PROMPTS + 1)][-1] == 0      # the cells' prompts stay unused


def test_a_loop_keeps_its_number_of_requests_in_flight_and_stops():
    peak: list[int] = []
    prompts = iter(enumerate([OK] * 10_000))
    loop = bench.Loop("level_3", (3, 0), seconds=0.3)
    rows, _ = asyncio.run(bench.run_loop(loop, prompts, bench.Pool(2, 1), sleeper(0.02, peak)))
    assert max(peak) == 3 and len(rows) >= 15 and {r["replica"] for r in rows} == {0}
    alone = bench.Loop("alone_first_1", bench.at(1, 1, 2), seconds=0.1)
    rows, _ = asyncio.run(bench.run_loop(alone, prompts, bench.Pool(2, 1), sleeper(0.001)))
    assert len(rows) > 3 and {(r["replica"], r["ahead"]) for r in rows} == {(1, 0)}


def test_one_request_at_every_busy_replica_is_streamed(tmp_path):
    loop = bench.Loop("both_8", (8, 8), seconds=0.2)
    rows, batches = asyncio.run(bench.run_loop(loop, iter(enumerate([OK] * 10_000)), bench.Pool(2, 1), sleeper(0.02)))
    for replica in (0, 1):
        own = [b for b in batches if b["replica"] == replica]
        assert [b["written"] for b in own] == [0, OK.write] * (len(own) // 2) and len(own) >= 10
        streamed = {b["i"]: float(b["t_s"]) for b in own if b["written"]}
        ends = {r["i"]: float(r["end_s"]) for r in rows if r["i"] in streamed}
        assert all(streamed[i] <= ends[i] < streamed[i] + 0.05 for i in streamed)
    bench.write_loop(tmp_path, "mid_both_8_0", rows, batches)
    with gzip.open(tmp_path / "mid_both_8_0_batches.csv.gz", "rt", encoding="utf-8") as f:
        assert tuple(next(csv.reader(f))) == bench.BATCH_FIELDS


class Answer:
    """aiohttp's answer to a request, whole or in pieces."""
    status = 200

    def __init__(self, written: list[int]) -> None:
        self.usage = [{"prompt_tokens": 12, "completion_tokens": k} for k in written]
        self.content = self.pieces()

    async def __aenter__(self) -> Answer:
        return self

    async def __aexit__(self, *_) -> None:
        return None

    async def json(self) -> dict:
        return {"usage": self.usage[-1]}

    async def pieces(self):
        for usage in self.usage:
            yield b"data: " + json.dumps({"choices": [], "usage": usage}).encode() + b"\n"
            yield b"\n"
        yield b'data: {"choices": []}\n'
        yield b"data: [DONE]\n"


def test_a_streamed_answer_tells_of_every_new_token_and_the_others_are_asked_for_whole():
    asked, heard = [], []

    class Session:
        def post(self, url: str, json: dict) -> Answer:
            asked.append((url, json))
            return Answer([0, 1, 2, 2, 4, 4])
    send = bench.http_send(Session(), [8101, 8102])
    assert asyncio.run(send(1, OK, heard.append)) == (12, 4) and heard == [1, 2, 4]
    assert asyncio.run(send(0, OK)) == (12, 4)
    (url, streamed), (_, whole) = asked
    assert ":8102/" in url and streamed == {**whole, **bench.STREAMED} and "stream" not in whole
    assert whole["max_tokens"] == OK.write and whole["ignore_eos"] is True


def test_a_cell_sends_on_time_whatever_has_come_back_and_keeps_failures():
    times = [0.0, 0.01, 0.02, 0.2]
    rows = asyncio.run(bench.run_cell("cell00", times, [0, 1, 1, 0], [OK, BAD], 2, bench.Pool(2, 1), sleeper(0.1)))
    assert [float(r["due_s"]) for r in rows] == times
    assert all(0 <= float(r["start_s"]) - float(r["due_s"]) < 0.05 for r in rows)
    assert [bool(r["error"]) for r in rows] == [False, True, True, False]
    with pytest.raises(ValueError):
        asyncio.run(bench.run_cell("cell00", times, [0], [OK], 1, bench.Pool(1, 1), sleeper(0.0)))


def test_the_pick_is_the_proxys_two_random_choices():
    pool = bench.Pool(2, 3)
    pool.held = [5, 0]
    picks = Counter(pool.pick(2) for _ in range(4000))
    assert 0.22 < picks[0] / 4000 < 0.28                        # only when both draws fall on it
    assert {pool.pick(1) for _ in range(50)} == {0}


def test_a_request_that_takes_too_long_is_a_row_with_an_error(monkeypatch):
    monkeypatch.setattr(bench, "TIMEOUT_S", 0.02)
    rows = asyncio.run(bench.run_cell("c", [0.0], [0], [OK], 1, bench.Pool(1, 1), sleeper(1.0)))
    assert rows[0]["error"].startswith("TimeoutError") and bench.Pool(1, 1).held == [0]


def test_the_rows_are_written_as_a_table(tmp_path):
    rows = asyncio.run(bench.run_cell("c", [0.0], [0], [OK], 1, bench.Pool(1, 1), sleeper(0.0)))
    bench.write_rows(tmp_path / "c.csv.gz", rows)
    with gzip.open(tmp_path / "c.csv.gz", "rt", encoding="utf-8") as f:
        back = list(csv.DictReader(f))
    assert tuple(back[0]) == bench.FIELDS and (back[0]["prompt_tokens"], back[0]["answer_tokens"]) == ("12", "48")
    assert "1 requests, 0 failed" in bench.summary(rows, 1.0) and "48 tokens/s" in bench.summary(rows, 1.0)


def test_a_machine_that_refuses_to_hold_the_clock_is_recorded(monkeypatch):
    class Done:
        returncode, stdout, stderr = 4, "", "Insufficient Permissions"
    monkeypatch.setattr(bench.subprocess, "run", lambda *a, **k: Done())
    said = bench.hold_clock()
    assert {x["code"] for x in said.values()} == {4} and len(said) == 2
    assert all("Insufficient" in x["said"] for x in said.values())
