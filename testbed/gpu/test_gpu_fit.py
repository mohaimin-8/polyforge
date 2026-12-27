"""The GPU pools' costs from closed loops that were made with known ones, batch after batch."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pytest

import gpu_fit
import gpu_load
import made_loops
from made_loops import COSTS, SPEED, STEPS_S


@pytest.fixture(scope="module")
def lengths(made) -> dict:
    return gpu_fit.read_lengths(made / "lengths.csv.gz")


@pytest.fixture(scope="module")
def fitted(made, lengths) -> dict:
    return {tier: gpu_fit.fit(made / tier, lengths, gpu_load.SLOTS) for tier in gpu_load.MODELS}


def test_every_pool_gets_the_costs_its_loops_were_made_with(fitted):
    assert {tier: list(p["pools"]) for tier, p in fitted.items()} == {"mid": ["1", "2"], "large": ["1"]}
    for tier, p in fitted.items():
        for n, x in p["pools"].items():
            law, speed = x["law"], SPEED[int(n)]
            assert law["levels"] == list(gpu_load.LEVELS)
            assert law["steps_s"] == pytest.approx([s / speed for s in STEPS_S], rel=0.03), (tier, n)
            assert law["per_prompt_s"] == pytest.approx(COSTS.per_prompt_s / speed, rel=0.03)
            assert law["prompt_fixed_s"] == pytest.approx(COSTS.prompt_fixed_s / speed, abs=0.004)
            assert x["costs"]["steps_s"][11] == pytest.approx((law["steps_s"][3] + law["steps_s"][4]) / 2)
            assert len(x["costs"]["steps_s"]) == gpu_load.SLOTS and x["log_speed_sd"] < 0.02


def test_every_loop_runs_at_its_pools_law_and_the_warm_up_is_left_out(fitted):
    speeds = {(m["loop"], m["replica"]): m["speed"] for p in fitted.values() for x in p["pools"].values()
              for m in x["loops"]}
    assert {("x1_k1_0", 0), ("x2_k64_1", 0), ("x2_k64_1", 1)} <= set(speeds)
    assert len(speeds) == 3 * len(gpu_load.LEVELS) * gpu_load.TURNS and all(0.97 < v < 1.03 for v in speeds.values())


STREAMED = {7: (50, 20)}
EVENTS = [gpu_fit.Seen(t, n, 7) for n, t in enumerate([0.0, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6])]


def test_a_batch_knows_who_was_in_it_and_whose_prompt_it_read():
    # Beside the streamed request: one that comes while the batch to 1.2 runs and leaves at 1.5, one that waits for it
    everyone = np.array([[0.0, 9.0, 50], [1.101, 1.502, 70], [1.103, 9.0, 90]])
    parts, seconds = gpu_fit.seen_batches(everyone, EVENTS, False, (0.0, 9.0), STREAMED, 2)
    assert parts.tolist() == [[0, 0, 1], [1, 70, 2], [0, 0, 2], [0, 0, 2], [1, 90, 2]]
    assert seconds == pytest.approx([0.1] * 5)
    late, _ = gpu_fit.seen_batches(everyone, EVENTS, False, (1.25, 1.55), STREAMED, 2)
    assert late.tolist() == [[0, 0, 2], [0, 0, 2]]


def test_two_tokens_in_one_piece_hide_a_batch_and_the_one_after_it():
    everyone = np.array([[0.0, 9.0, 50], [0.5, 9.0, 70]])
    parts, _ = gpu_fit.seen_batches(everyone, EVENTS[:4] + EVENTS[5:], False, (0.0, 9.0), STREAMED, 64)
    assert parts.tolist() == [[0, 0, 2]] * 2


def test_a_lone_request_is_read_at_once():
    parts, seconds = gpu_fit.seen_batches(np.array([[0.0, 9.0, 50]]), EVENTS, True, (0.0, 9.0), STREAMED, 64)
    assert parts.tolist() == [[1, 50, 1]] + [[0, 0, 1]] * 6 and seconds[0] == 1.0


def test_a_number_between_two_levels_counts_for_both():
    counted = gpu_fit.shares(np.array([[0, 0, 1], [2, 90, 6], [0, 0, 64]], dtype=float), (1, 4, 8, 64))
    assert counted.tolist() == [[0, 0, 1, 0, 0, 0], [2, 90, 0, 0.5, 0.5, 0], [0, 0, 0, 0, 0, 1]]


def test_the_lone_time_and_the_capacity_follow_from_the_costs(fitted):
    prompts = made_loops.prompts()
    read, write = (np.array([getattr(p, x) for p in prompts], dtype=float) for x in ("read", "write"))
    alone = COSTS.prompt_fixed_s + COSTS.per_prompt_s * read + STEPS_S[0] * write
    full = COSTS.prompt_fixed_s + COSTS.per_prompt_s * read + STEPS_S[-1] / gpu_load.SLOTS * write
    for n, x in fitted["mid"]["pools"].items():
        assert x["l0_s"] == pytest.approx(alone.mean() / SPEED[int(n)], rel=0.03)
        assert x["capacity_rps"] == pytest.approx(SPEED[int(n)] / full.mean(), rel=0.03)


def test_both_forms_get_the_same_pool(fitted):
    pool, slots = fitted["mid"]["pools"]["2"], gpu_load.SLOTS
    host, plant = gpu_fit.host(pool, "mid", slots), gpu_fit.plant(pool, "mid", slots, pool["l0_s"])
    tier = plant.tiers["mid"]
    assert host.slots == plant.slots == slots and host.timeout_s == plant.timeout_s == gpu_load.TIMEOUT_S
    assert host.gamma == plant.gamma == 0.0 and tier.sigma == pytest.approx(pool["sigma"])
    assert [tier.speed(k) for k in (0.0, 0.5, 1.0)] == pytest.approx([0.0, 0.5, 1.0], abs=0.01)
    assert tier.speed(3.5) == pytest.approx((pool["speeds"][3] + pool["speeds"][4]) / 2)
    assert tier.speed(64) == tier.speed(200) == pool["speeds"][64]
    assert tier.speed(64) / tier.l0_s == pytest.approx(pool["capacity_rps"])


@pytest.fixture()
def copy(made, tmp_path) -> Path:
    return Path(shutil.copytree(made / "large", tmp_path / "large"))


def test_a_server_that_counts_other_lengths_is_noticed(copy, lengths):
    with pytest.raises(ValueError, match="other lengths"):
        gpu_fit.fit(copy, dict.fromkeys(lengths, (1, 8)), gpu_load.SLOTS)


def test_loops_without_a_batch_law_are_refused(copy, lengths):
    prompts, under_way = np.arange(59.0) % 2, np.tile([1.0, 2.0, 2.0], 20)[:59]
    parts = np.column_stack([prompts, 30 * prompts * (np.arange(59) % 7), under_way])
    faster = gpu_fit.At("x1_k2_0", 1, 0, 2, 9, parts, 0.2 - 0.001 * parts[:, 1])
    with pytest.raises(ValueError, match="no batch law"):
        gpu_fit.fit_law([faster])
    gpu_load.write_rows(copy / "x1_k2_0_batches.csv.gz", [], gpu_load.BATCH_FIELDS)
    with pytest.raises(ValueError, match="x1_k2_0: no batch was seen"):
        gpu_fit.fit(copy, lengths, gpu_load.SLOTS)


def test_the_tables_show_every_pool_and_loop(made, capsys):
    assert gpu_fit.main(["--session", str(made), "--tier", "mid"]) == 0
    text = capsys.readouterr().out
    assert "| pool | step(1) ms |" in text and "| mid x2 | x2_k64_1 | 1 | 64 |" in text
    law = text.split("\n\n")[0].splitlines()
    assert len(law) == 4 and len({line.count("|") for line in law}) == 1
