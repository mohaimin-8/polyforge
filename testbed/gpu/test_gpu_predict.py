"""The step form with and without its memory: alike while nothing waits, far apart once something does."""

from __future__ import annotations

import numpy as np
import pytest

import batch_sim as bs
import gpu_predict
import gpu_score
import rehearsal_report as rr

SLO_S = 5.34


def both_forms(rate_rps: float) -> tuple[dict, dict]:
    """Even arrivals over 600 s, 200-token prompts and 64-token answers, on one replica of the rehearsal's 3B model."""
    p = rr.folders("mid")[1]
    asks = [bs.Ask(float(t), "mid", 200, 64) for t in np.arange(0, 600, 1 / rate_rps)]
    args = {"cell": 0, "tier": "mid", "replicas": 1}, asks, p["pools"]["1"], p["slots"], SLO_S
    return gpu_predict.by_steps(*args), gpu_predict.by_fresh_steps(*args)


def test_without_a_backlog_memory_changes_little():
    remembers, forgets = both_forms(0.5)
    assert forgets["attainment"] == pytest.approx(remembers["attainment"], abs=0.02)
    assert forgets["mean_latency_s"] == pytest.approx(remembers["mean_latency_s"], rel=0.15)
    assert forgets["throughput_rps"] == pytest.approx(remembers["throughput_rps"], rel=0.02)


def test_above_capacity_only_the_form_with_memory_sees_the_backlog():
    remembers, forgets = both_forms(16.0)
    assert remembers["attainment"] < 0.1 < forgets["attainment"]
    assert remembers["mean_latency_s"] > 3 * forgets["mean_latency_s"]


@pytest.mark.parametrize("steps, forgets, expected", [(True, False, True), (True, True, False), (False, False, False)])
def test_memory_matters_only_if_the_form_that_remembers_passes_and_its_twin_does_not(steps, forgets, expected):
    assert gpu_score.memory_matters({"steps": {"both": steps}, "forgets": {"both": forgets}}) is expected
