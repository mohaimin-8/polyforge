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


def test_every_pool_is_measured_at_every_level_twice_in_an_order_of_its_own():
    plan = bench.loops(bench.MODELS["mid"])
    names, workers = [x.name for x in plan], {x.name: x.workers for x in plan}
    assert names[0] == "warm" and plan[0].seconds == bench.WARM_S and len(names) == len(set(names))
    every = [f"x{n}_k{k}" for n in (1, 2) for k in bench.LEVELS]
    turns = [[x.removesuffix(f"_{t}") for x in names[1:] if x.endswith(f"_{t}")] for t in range(bench.TURNS)]
    assert names[1:] == [f"{x}_{t}" for t, own in enumerate(turns) for x in own]
    assert all(sorted(own) == sorted(every) for own in turns) and turns[0] != turns[1]
    assert workers["warm"] == (64, 64) and workers["x1_k16_0"] == (16, 0) and workers["x2_k8_1"] == (8, 8)
    assert [x.name for x in bench.loops(bench.MODELS["mid"])] == names
    assert all(len(x.workers) == 1 for x in bench.loops(bench.MODELS["large"]))
    assert bench.LEVELS[0] == 1 and bench.LEVELS[-1] == bench.SLOTS
    after = {x.name: x.workers for x in bench.loops_after(bench.MODELS["mid"])}
    assert after == {"x1_k1_after": (1, 0), "x1_k64_after": (64, 0), "x2_k1_after": (1, 1), "x2_k64_after": (64, 64)}


def test_the_replicas_have_gpus_of_their_own():
    mid, large = bench.MODELS["mid"], bench.MODELS["large"]
    assert [bench.gpus_of(mid, r) for r in range(mid.replicas)] == ["0", "1"]
    assert bench.gpus_of(large, 0) == "0,1"
    command = bench.server_command(large, 8101)
    assert command[command.index("--tensor-parallel-size") + 1] == "2"
    assert command[command.index("--revision") + 1] == large.revision


def test_a_setting_changes_nothing_but_its_own_flags():
    plain, eager = (bench.server_command(bench.MODELS["mid"], 8101, e) for e in ("graphs", "eager"))
    assert eager == [*plain, "--enforce-eager"] and bench.ENGINE in bench.ENGINES
    assert [x.workers for x in bench.probe_loops(bench.MODELS["mid"])] == [
        (16, 16), (1, 1), (1, 0), (8, 0), (64, 0), (64, 64)]


def test_a_setting_that_does_not_start_is_a_result(monkeypatch, tmp_path):
    class Refuses:
        def __init__(self, tier, out, engine):
            self.model, self.engine = bench.MODELS[tier], engine

        def __enter__(self):
            if self.engine != "graphs":
                raise RuntimeError("mid replica 0 exited with 1")
            return self

        def __exit__(self, *_):
            return None
    monkeypatch.setattr(bench, "Servers", Refuses)
    monkeypatch.setattr(bench, "measure_loops", lambda servers, plan, prompts, record: {"loops": len(plan)})
    record = bench.do_probe([OK], tmp_path)
    assert record["graphs"] == {"loops": 6} and list(record) == list(bench.ENGINES)
    assert record["eager"] == {"failed": "mid replica 0 exited with 1"}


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
    alone = bench.Loop("alone", (0, 1), seconds=0.1)
    rows, _ = asyncio.run(bench.run_loop(alone, prompts, bench.Pool(2, 1), sleeper(0.001)))
    assert len(rows) > 3 and {(r["replica"], r["ahead"]) for r in rows} == {(1, 0)}


def test_one_request_at_every_busy_replica_is_streamed():
    loop = bench.Loop("both_8", (8, 8), seconds=0.2)
    rows, batches = asyncio.run(bench.run_loop(loop, iter(enumerate([OK] * 10_000)), bench.Pool(2, 1), sleeper(0.02)))
    for replica in (0, 1):
        own = [b for b in batches if b["replica"] == replica]
        assert [b["written"] for b in own] == [0, OK.write] * (len(own) // 2) and len(own) >= 10
        streamed = {b["i"]: float(b["t_s"]) for b in own if b["written"]}
        ends = {r["i"]: float(r["end_s"]) for r in rows if r["i"] in streamed}
        assert all(streamed[i] <= ends[i] < streamed[i] + 0.05 for i in streamed)


class Pool:
    """gpu_load.Servers without servers."""

    def __init__(self, out: Path) -> None:
        self.tier, self.model, self.out = "mid", bench.MODELS["mid"], out


@pytest.fixture()
def pool(monkeypatch, tmp_path) -> Pool:
    async def with_client(servers, work) -> None:
        await work(sleeper(0.01))
    monkeypatch.setattr(bench, "with_client", with_client)
    return Pool(tmp_path)


def header(path: Path) -> tuple[str, ...]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return tuple(next(csv.reader(f)))


def test_the_loops_of_a_model_leave_two_files_each_and_their_record(pool, tmp_path):
    plan = [bench.Loop("x1_k2_0", (2, 0), 0.05), bench.Loop("x2_k1_0", (1, 1), 0.05)]
    done = bench.measure_loops(pool, plan, [OK] * 9, "loops.json")
    assert header(tmp_path / "x2_k1_0.csv.gz") == bench.FIELDS
    assert header(tmp_path / "x2_k1_0_batches.csv.gz") == bench.BATCH_FIELDS
    record = json.loads((tmp_path / "loops.json").read_text(encoding="utf-8"))
    assert list(record) == ["x1_k2_0", "x2_k1_0"] == list(done)
    assert (record["x1_k2_0"]["workers"], record["x1_k2_0"]["seconds"]) == ([2, 0], 0.05)


def test_the_cells_of_a_model_run_in_their_order_and_no_latency_is_printed(pool, tmp_path, capsys):
    (tmp_path / "inputs").mkdir()
    for n in (3, 12):
        with gzip.open(bench.schedule_file(tmp_path, n), "wt", encoding="utf-8") as f:
            f.write("t,prompt\n0.0,0\n0.02,1\n")
    done = bench.run_cells(pool, [{"cell": 12, "replicas": 2}, {"cell": 3, "replicas": 1}], [OK, BAD], 5)
    assert list(done) == ["cell12", "cell03"] and header(tmp_path / "cell12.csv.gz") == bench.FIELDS
    printed = capsys.readouterr().out
    assert "cell03: 2 requests, 1 failed, took 0 s" in printed and "median" not in printed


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
