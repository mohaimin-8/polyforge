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

COSTS = bs.Costs(base_s=0.030, per_answer_s=0.0008, per_prompt_s=0.0003, prompt_fixed_s=0.004, cores=1)
GAMMA = -0.06
TURNAROUND_S = 0.002             # from an answer to the arrival of the next request
PROMPTS = 400


def lengths(seed: int = 3) -> list[gpu_load.Prompt]:
    rng = np.random.default_rng(seed)
    return [gpu_load.Prompt(f"p{i}", int(r), int(w)) for i, (r, w) in enumerate(
        zip(rng.integers(25, 500, PROMPTS), np.clip(rng.lognormal(3.8, 0.8, PROMPTS), 8, 128).astype(int)))]


class Replica:
    """A server that works as batch_sim's pods do, and k clients that each send their next request at once."""

    def __init__(self, k: int, seconds: float, speed: float, prompts: list, rng: np.random.Generator) -> None:
        self.k, self.seconds, self.speed, self.prompts, self.rng = k, seconds, speed, prompts, rng
        self.waiting: list[dict] = []
        self.under_way: list[dict] = []
        self.done: list[dict] = []

    def send(self, t: float) -> None:
        i = int(self.rng.integers(len(self.prompts)))
        self.waiting.append({"i": i, "start": t, "left": self.prompts[i].write})

    def run(self) -> list[dict]:
        for _ in range(self.k):
            self.send(0.0)
        now = 0.0
        while self.waiting or self.under_way:
            here = [r for r in self.waiting if r["start"] <= now]
            if not here and not self.under_way:
                now = min(r["start"] for r in self.waiting)
                continue
            new = here[:gpu_load.SLOTS - len(self.under_way)]
            taken = {id(r) for r in new}
            self.waiting = [r for r in self.waiting if id(r) not in taken]
            self.under_way += new
            now += COSTS.batch_s(len(self.under_way), [self.prompts[r["i"]].read for r in new]) / self.speed
            for r in self.under_way:
                r["left"] -= 1
            for r in [r for r in self.under_way if r["left"] == 0]:
                self.done.append({**r, "end": now})
                if now < self.seconds:
                    self.send(now + TURNAROUND_S)
            self.under_way = [r for r in self.under_way if r["left"]]
        return self.done


@pytest.fixture(scope="module")
def folder(tmp_path_factory) -> Path:
    out, rng, runs, prompts = tmp_path_factory.mktemp("loops"), np.random.default_rng(1), {}, lengths()
    for tier, model in gpu_load.MODELS.items():
        for loop in gpu_load.loops(model):
            name, busy, rows = f"{tier}_{loop.name}", sum(1 for k in loop.workers if k), []
            for replica, k in enumerate(loop.workers):
                made = Replica(k, loop.seconds, math.exp(GAMMA * (busy - 1)), prompts, rng).run()
                rows += [dict(zip(gpu_load.FIELDS, (loop.name, r["i"], replica, "", f"{r['start']:.4f}",
                                                    f"{r['end']:.4f}", k - 1, prompts[r["i"]].read,
                                                    prompts[r["i"]].write, ""))) for r in made]
            gpu_load.write_rows(out / f"{name}.csv.gz", rows)
            runs[name] = {"tier": tier, "workers": loop.workers, "skip_s": gpu_load.SKIP_S, "seconds": loop.seconds}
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
        got, true = x["costs"], COSTS.__dict__
        assert (got["base_s"], got["per_answer_s"], got["per_prompt_s"]) == pytest.approx(
            (true["base_s"], true["per_answer_s"], true["per_prompt_s"]), rel=0.05), tier
        assert got["prompt_fixed_s"] == pytest.approx(true["prompt_fixed_s"], abs=0.01) and got["cores"] == 1
        assert x["log_speed_sd"] < 0.02
    assert fitted["tiers"]["mid"]["gamma"] == pytest.approx(GAMMA, abs=0.015)
    assert fitted["tiers"]["large"]["gamma"] == 0.0


def test_every_loop_runs_at_the_laws_speed_a_queue_or_not(fitted):
    speeds = {m["loop"]: m["speed"] for x in fitted["tiers"].values() for m in x["loops"] if not m["others"]}
    assert {"mid_level_96_0", "mid_level_2_1", "large_alone_last_0"} <= set(speeds)
    assert all(v == pytest.approx(1.0, abs=0.05) for v in speeds.values()), speeds
    assert not any("warm" in name for name in speeds)


def test_the_target_and_the_capacity_follow_from_the_costs(fitted):
    prompts = lengths()
    need = COSTS.prompt_fixed_s + COSTS.per_prompt_s * np.mean([p.read for p in prompts]) + (
        COSTS.base_s / gpu_load.SLOTS + COSTS.per_answer_s) * np.mean([p.write for p in prompts])
    alone = np.mean([COSTS.prompt_fixed_s + COSTS.per_prompt_s * p.read
                     + (COSTS.base_s + COSTS.per_answer_s) * p.write for p in prompts])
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


def test_loops_without_a_batch_law_are_refused():
    row = gpu_fit.Served
    rows = tuple(row("x", "mid", 0.0, 5.0 - 0.04 * a, 30.0 + a % 7, float(a), 5.0) for a in range(10, 100))
    with pytest.raises(ValueError, match="no batch law"):
        gpu_fit.fit_costs([gpu_fit.At("mid_level_2_0", "mid", 0, k, 0, (0.0, 90.0), rows) for k in (1, 2, 8)])


def test_the_report_and_the_failures(folder, capsys):
    assert gpu_fit.main(["--loops", str(folder)]) == 0
    text = (folder / "LOOPS.md").read_text(encoding="utf-8")
    assert "0 requests failed" in text and "| mid_both_64_1 | 1 | 64 | 1 |" in text and "0123456" in text
    assert "no rights" in text
    parameters = json.loads((folder / "parameters.json").read_text(encoding="utf-8"))
    assert parameters["slots"] == gpu_load.SLOTS and parameters["engine"] == "eager"
    assert batch_fit.rounded(parameters) == parameters
