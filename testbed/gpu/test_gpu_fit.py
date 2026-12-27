"""The GPU pools' costs from closed loops that were made with known ones, batch after batch."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gpu_fit  # noqa: E402
import gpu_load  # noqa: E402
import batch_fit  # noqa: E402
import batch_sim as bs  # noqa: E402

LAW = {"base_s": 0.030, "per_answer_s": 0.0008, "per_prompt_s": 0.0003}
STEPS = batch_fit.line_steps(LAW["base_s"], LAW["per_answer_s"], gpu_load.SLOTS)
COSTS = bs.Costs(STEPS, LAW["per_prompt_s"], prompt_fixed_s=0.004, cores=1)
GAMMA = -0.06
HEARD_S = (0.001, 0.004)         # until the client hears of something, and until the server gets a request
PROMPTS = 400


def lengths(seed: int = 3) -> list[gpu_load.Prompt]:
    rng = np.random.default_rng(seed)
    return [gpu_load.Prompt(f"p{i}", int(r), int(w)) for i, (r, w) in enumerate(
        zip(rng.integers(25, 500, PROMPTS), np.clip(rng.lognormal(3.8, 0.8, PROMPTS), 8, 128).astype(int)))]


class Replica:
    """A server that works as batch_sim's pods do, and k clients that each send their next request at once. The first
    client's answers are streamed. The client hears of everything a little later, never the same little."""

    def __init__(self, k: int, seconds: float, speed: float, prompts: list, rng: np.random.Generator) -> None:
        self.k, self.seconds, self.speed, self.prompts, self.rng = k, seconds, speed, prompts, rng
        self.waiting: list[dict] = []
        self.under_way: list[dict] = []
        self.done: list[dict] = []
        self.seen: list[tuple[int, float, int]] = []

    def later(self, t: float) -> float:
        return t + float(self.rng.uniform(*HEARD_S))

    def send(self, t: float, client: int) -> None:
        i = int(self.rng.integers(len(self.prompts)))
        self.waiting.append({"i": i, "client": client, "start": t, "comes": self.later(t),
                             "left": self.prompts[i].write})
        if client == 0:
            self.seen.append((i, t, 0))

    def batch(self, now: float) -> float:
        here = sorted((r for r in self.waiting if r["comes"] <= now), key=lambda r: r["comes"])
        new = here[:gpu_load.SLOTS - len(self.under_way)]
        taken = {id(r) for r in new}
        self.waiting = [r for r in self.waiting if id(r) not in taken]
        self.under_way += new
        end = now + COSTS.batch_s(len(self.under_way), [self.prompts[r["i"]].read for r in new]) / self.speed
        for r in self.under_way:
            r["left"] -= 1
            if r["client"] == 0:
                self.seen.append((r["i"], self.later(end), self.prompts[r["i"]].write - r["left"]))
            if r["left"] == 0:
                heard = self.later(end)
                self.done.append({**r, "end": heard})
                if heard < self.seconds:
                    self.send(heard + 0.0002, r["client"])
        self.under_way = [r for r in self.under_way if r["left"]]
        return end

    def run(self) -> None:
        for client in range(self.k):
            self.send(0.0, client)
        now = 0.0
        while self.waiting or self.under_way:
            if not self.under_way:
                now = max(now, min(r["comes"] for r in self.waiting))
            now = self.batch(now)


@pytest.fixture(scope="module")
def folder(tmp_path_factory) -> Path:
    out, rng, runs, prompts = tmp_path_factory.mktemp("loops"), np.random.default_rng(1), {}, lengths()
    for tier, model in gpu_load.MODELS.items():
        for loop in gpu_load.loops(model):
            busy, rows, pieces = sum(1 for k in loop.workers if k), [], []
            for replica, k in enumerate(loop.workers):
                made = Replica(k, loop.seconds, math.exp(GAMMA * (busy - 1)), prompts, rng)
                made.run()
                rows += [dict(zip(gpu_load.FIELDS, (loop.name, r["i"], replica, "", f"{r['start']:.4f}",
                                                    f"{r['end']:.4f}", k - 1, prompts[r["i"]].read,
                                                    prompts[r["i"]].write, ""))) for r in made.done]
                pieces += [dict(zip(gpu_load.BATCH_FIELDS, (i, replica, f"{t:.4f}", n))) for i, t, n in made.seen]
            gpu_load.write_loop(out, f"{tier}_{loop.name}", rows, pieces)
            runs[f"{tier}_{loop.name}"] = {"tier": tier, "workers": loop.workers, "skip_s": gpu_load.SKIP_S,
                                           "seconds": loop.seconds}
    gpu_load.write_lengths(out / "lengths.csv.gz", prompts)
    environment = {"vllm": "0", "torch": "0", "cpus": 4, "gpus": ["T4", "T4"], "commit": "0123456789"}
    (out / "meta.json").write_text(json.dumps(
        {"runs": runs, "slots": gpu_load.SLOTS, "engine": "eager", "environment": environment,
         "clock": {"--lock": {"code": 4, "said": "no rights"}}}), encoding="utf-8")
    return out


@pytest.fixture(scope="module")
def fitted(folder) -> dict:
    loops, meta, _ = gpu_fit.read_loops(folder)
    return gpu_fit.fit(loops, gpu_fit.read_lengths(folder), meta)


def test_the_fit_finds_the_costs_the_loops_were_made_with(fitted):
    for tier, x in fitted["tiers"].items():
        assert {k: x["law"][k] for k in LAW} == pytest.approx(LAW, rel=0.02), tier
        assert x["law"]["prompt_fixed_s"] == pytest.approx(COSTS.prompt_fixed_s, abs=0.004)
        assert x["costs"]["steps_s"] == pytest.approx(COSTS.steps_s, rel=0.02) and x["costs"]["cores"] == 1
        assert x["log_speed_sd"] < 0.01
    assert fitted["tiers"]["mid"]["gamma"] == pytest.approx(GAMMA, abs=0.005)
    assert fitted["tiers"]["large"]["gamma"] == 0.0


def test_every_loop_runs_at_the_laws_speed_a_queue_or_not(fitted):
    speeds = {m["loop"]: m["speed"] for x in fitted["tiers"].values() for m in x["loops"] if not m["others"]}
    assert {"mid_level_96_0", "mid_level_2_1", "large_alone_last_0"} <= set(speeds)
    assert all(v == pytest.approx(1.0, abs=0.02) for v in speeds.values()), speeds
    assert not any("warm" in name for name in speeds)


STREAMED = {7: (50, 20)}
EVENTS = [gpu_fit.Seen(t, n, 7) for n, t in enumerate([0.0, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6])]


def test_a_batch_knows_who_was_in_it_and_whose_prompt_it_read():
    # Beside the streamed request: one that comes while the batch to 1.2 runs and leaves at 1.5, one that waits for it
    everyone = np.array([[0.0, 9.0, 50], [1.101, 1.502, 70], [1.103, 9.0, 90]])
    parts, seconds = gpu_fit.seen_batches(everyone, EVENTS, False, (0.0, 9.0), STREAMED, 2)
    assert parts.tolist() == [[0, 0, 1, 1], [1, 70, 1, 2], [0, 0, 1, 2], [0, 0, 1, 2], [1, 90, 1, 2]]
    assert seconds == pytest.approx([0.1] * 5)
    late, _ = gpu_fit.seen_batches(everyone, EVENTS, False, (1.25, 1.55), STREAMED, 2)
    assert late.tolist() == [[0, 0, 1, 2], [0, 0, 1, 2]]


def test_two_tokens_in_one_piece_hide_a_batch_and_the_one_after_it():
    everyone = np.array([[0.0, 9.0, 50], [0.5, 9.0, 70]])
    parts, _ = gpu_fit.seen_batches(everyone, EVENTS[:4] + EVENTS[5:], False, (0.0, 9.0), STREAMED, 64)
    assert parts.tolist() == [[0, 0, 1, 2]] * 2


def test_a_lone_request_is_read_at_once():
    parts, seconds = gpu_fit.seen_batches(np.array([[0.0, 9.0, 50]]), EVENTS, True, (0.0, 9.0), STREAMED, 64)
    assert parts.tolist() == [[1, 50, 1, 1]] + [[0, 0, 1, 1]] * 6 and seconds[0] == 1.0


def test_the_target_and_the_capacity_follow_from_the_costs(fitted):
    prompts = lengths()
    need = COSTS.prompt_fixed_s + COSTS.per_prompt_s * np.mean([p.read for p in prompts]) + (
        LAW["base_s"] / gpu_load.SLOTS + LAW["per_answer_s"]) * np.mean([p.write for p in prompts])
    alone = np.mean([COSTS.prompt_fixed_s + COSTS.per_prompt_s * p.read
                     + COSTS.steps_s[0] * p.write for p in prompts])
    mid = fitted["tiers"]["mid"]
    assert mid["capacity_rps"] == pytest.approx(1 / need, rel=0.03) and mid["l0_s"] == pytest.approx(alone, rel=0.03)
    assert fitted["slo_s"] == pytest.approx(3 * mid["l0_s"], abs=1e-3)


def test_both_forms_get_the_same_pool(fitted):
    host, pool = gpu_fit.host(fitted, "mid"), gpu_fit.plant(fitted, "mid")
    tier, p = pool.tiers["mid"], fitted["tiers"]["mid"]
    assert host.slots == pool.slots == gpu_load.SLOTS and host.timeout_s == pool.timeout_s == gpu_load.TIMEOUT_S
    assert host.gamma == pool.gamma == p["gamma"] and tier.sigma == pytest.approx(p["sigma"])
    assert [tier.speed(k) for k in (0.0, 0.5, 1.0)] == pytest.approx([0.0, 0.5, 1.0], abs=0.01)
    assert tier.speed(3.5) == pytest.approx((p["speeds"][3] + p["speeds"][4]) / 2)
    assert tier.speed(64) == tier.speed(200) == p["speeds"][64]
    assert tier.speed(64) / tier.l0_s == pytest.approx(p["capacity_rps"])


def test_a_server_that_counts_other_lengths_is_noticed(folder, tmp_path):
    for path in folder.iterdir():
        (tmp_path / path.name).write_bytes(path.read_bytes())
    gpu_load.write_lengths(tmp_path / "lengths.csv.gz", [gpu_load.Prompt("p", 1, 8)] * PROMPTS)
    with pytest.raises(ValueError, match="other lengths"):
        gpu_fit.read_loops(tmp_path)


def test_loops_without_a_batch_law_are_refused(folder, tmp_path):
    under_way = np.arange(1.0, 60.0)
    parts = np.column_stack([under_way % 2, 30 * (under_way % 7), np.ones(59), under_way])
    faster = gpu_fit.At("mid_level_2_0", "mid", 0, 2, 0, 9, parts, 0.2 - 0.002 * under_way + 0.001 * (under_way % 7))
    with pytest.raises(ValueError, match="no batch law"):
        gpu_fit.fit_law([faster])
    for path in folder.iterdir():
        (tmp_path / path.name).write_bytes(path.read_bytes())
    gpu_load.write_rows(tmp_path / "mid_level_2_0_batches.csv.gz", [], gpu_load.BATCH_FIELDS)
    with pytest.raises(ValueError, match="mid_level_2_0: no batch was seen"):
        gpu_fit.read_loops(tmp_path)


def test_the_report_and_the_failures(folder, capsys):
    assert gpu_fit.main(["--loops", str(folder)]) == 0
    text = (folder / "LOOPS.md").read_text(encoding="utf-8")
    assert "0 requests failed" in text and "| mid_both_64_1 | 1 | 64 | 1 |" in text and "0123456" in text
    assert "no rights" in text
    parameters = json.loads((folder / "parameters.json").read_text(encoding="utf-8"))
    assert parameters["slots"] == gpu_load.SLOTS and parameters["engine"] == "eager"
    assert batch_fit.rounded(parameters) == parameters
