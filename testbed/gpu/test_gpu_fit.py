"""The parameters of the GPU pools from loops whose speeds are known."""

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

LINE = (0.10, 0.0005, 0.03)          # seconds: fixed, per prompt token, per answer token
GAMMA = -0.06


def true_speed(k: float) -> float:
    """1 alone, towards 5 in a full batch: no power of k."""
    return 5.0 * k / (k + 4.0)


def loop_rows(loop: gpu_load.Loop, rng: np.random.Generator) -> list[dict]:
    """What gpu_load.run_loop would write if every replica worked at true_speed."""
    rows, busy = [], sum(1 for k in loop.workers if k)
    for replica, k in enumerate(loop.workers):
        for _ in range(k):
            t, left = 0.0, loop.requests if loop.requests is not None else math.inf
            while left > 0 and (loop.requests is not None or t < loop.seconds):
                prompt, answer = int(rng.integers(20, 400)), int(rng.integers(40, 49))
                alone = LINE[0] + LINE[1] * prompt + LINE[2] * answer
                speed = true_speed(min(k, gpu_load.SLOTS)) * math.exp(GAMMA * (busy - 1))
                end = t + alone * k / speed
                rows.append(dict(zip(gpu_load.FIELDS, (loop.name, len(rows), replica, "", f"{t:.4f}", f"{end:.4f}",
                                                       k - 1, prompt, answer, ""))))
                t, left = end, left - 1
    return rows


@pytest.fixture(scope="module")
def folder(tmp_path_factory) -> Path:
    out, rng, runs = tmp_path_factory.mktemp("loops"), np.random.default_rng(1), {}
    for tier, model in gpu_load.MODELS.items():
        for loop in gpu_load.loops(model):
            name = f"{tier}_{loop.name}"
            gpu_load.write_rows(out / f"{name}.csv.gz", loop_rows(loop, rng))
            runs[name] = {"tier": tier, "workers": loop.workers, "skip_s": gpu_load.SKIP_S, "seconds": loop.seconds}
    environment = {"vllm": "0", "torch": "0", "cpus": 4, "gpus": ["T4", "T4"], "commit": "0123456789"}
    (out / "meta.json").write_text(json.dumps({"runs": runs, "slots": gpu_load.SLOTS, "environment": environment}))
    return out


def test_the_fit_finds_the_speeds_the_loops_were_made_with(folder):
    p = gpu_fit.fit(*gpu_fit.read_loops(folder)[:2])
    for tier, x in p["tiers"].items():
        assert x["l0_s"] == pytest.approx(LINE[0] + LINE[1] * 209.5 + LINE[2] * 44, rel=0.03)
        assert (x["line"]["per_prompt_token_s"], x["line"]["per_answer_token_s"]) == pytest.approx(LINE[1:], rel=1e-2)
        assert len(x["speeds"]) == gpu_load.SLOTS + 1 and x["speeds"][:2] == [0.0, 1.0]
        for k in (2, 4, 8, 16, 32, 64):
            assert x["speeds"][k] == pytest.approx(true_speed(k), rel=0.06), (tier, k)
        assert x["capacity_rps"] == pytest.approx(true_speed(64) / x["l0_s"], rel=0.06)
        assert np.mean(x["sizes"]) == pytest.approx(1.0, abs=1e-4)
    assert p["tiers"]["mid"]["gamma"] == pytest.approx(GAMMA, abs=0.03) and p["tiers"]["large"]["gamma"] == 0.0
    assert p["slo_s"] == pytest.approx(3 * p["tiers"]["mid"]["l0_s"])


def test_the_model_reads_the_measured_speeds(folder):
    p = gpu_fit.fit(*gpu_fit.read_loops(folder)[:2])
    pool = gpu_fit.plant(p, "mid")
    tier = pool.tiers["mid"]
    assert [tier.speed(k) for k in (0.0, 0.5, 1.0)] == [0.0, 0.5, 1.0]
    assert tier.speed(3.5) == pytest.approx((p["tiers"]["mid"]["speeds"][3] + p["tiers"]["mid"]["speeds"][4]) / 2)
    assert tier.speed(64) == tier.speed(200) == p["tiers"]["mid"]["speeds"][64]
    assert pool.slots == gpu_load.SLOTS and pool.timeout_s == gpu_load.TIMEOUT_S


def test_a_curve_needs_a_full_batch():
    with pytest.raises(ValueError, match="fills a batch"):
        gpu_fit.curve([{"in_flight": 8, "others": 0, "speed": 3.0}], 64)


def test_the_report_and_the_failures(folder, capsys):
    assert gpu_fit.main(["--loops", str(folder)]) == 0
    text = (folder / "LOOPS.md").read_text(encoding="utf-8")
    assert "0 requests failed" in text and "| mid_both_64 | 1 | 64 | 1 |" in text and "0123456" in text
    assert json.loads((folder / "parameters.json").read_text())["slots"] == gpu_load.SLOTS
