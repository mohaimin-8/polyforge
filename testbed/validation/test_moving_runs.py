"""November's planner runs through the queue model: the runs, the cache whose budget moves, and the comparison."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import moving_runs as mr  # noqa: E402
import predict_queue as pq  # noqa: E402


def test_there_are_32_valid_runs_two_planners_on_each_of_16_demands():
    runs = mr.valid_runs()
    assert len(runs) == 32 and {(r.regime, r.arm) for r in runs} == {(g, a) for g in mr.REGIMES for a in mr.ARMS}
    assert len({r.schedule for r in runs}) == 16 and all((r.schedule >= 12100) == (r.regime == "high") for r in runs)


def test_every_log_can_be_read_and_begins_with_one_pod_per_tier():
    runs = mr.valid_runs()
    startups = mr.startup_times(runs)
    assert len(startups) == 220 and 1.0 < np.median(startups) < 15.0
    moves = {r: mr.read_changes(r.log(), r.start_unix, startups) for r in runs}
    assert all(first == {"small": 1, "mid": 1} for first, _, _ in moves.values())
    assert sum(len(changes) for _, changes, _ in moves.values()) > 300
    assert all(c.ready is None or c.ready >= c.t for _, changes, _ in moves.values() for c in changes)


def table(n: int) -> list[dict]:
    return [{"seq": i, "t": float(i), "tenant": "t00", "warmup": False, "vector_row": i} for i in range(n)]


def cell_of(vectors: np.ndarray) -> pq.CellCache:
    n = len(vectors)
    return pq.CellCache(table(n), vectors, [f"{i:032x}" for i in range(n)], np.full(n, 10), {"t00": 1})


def test_the_cache_is_shut_until_its_budget_comes_and_empties_when_it_goes():
    same = np.tile(np.array([[1.0, 0.0]], dtype=np.float32), (6, 1))
    cache = mr.MovingCache(cell_of(same))
    cache.store(0, 0.0)
    assert not cache.hit(1, 1.0)
    cache.set_budget("t00", 1, 1.5)
    cache.store(1, 2.0)
    assert cache.hit(2, 3.0)
    cache.set_budget("t00", 0, 3.5)
    assert not cache.hit(3, 4.0)


def rows() -> list[mr.Row]:
    out = []
    for k in range(6):
        for arm, more in (("joint", 0.0), ("per_knob", -0.02 * k)):
            real = 0.3 + 0.1 * k + more
            said = {"moving": 1.1 * real, "at_once": real, "held": 0.5, "apart": 0.9, "forgets": 1.2 - real}
            regime = "high" if k < 3 else "low"
            out.append(mr.Row(regime, k, arm, 12000 + k, {"attainment": real, "mean_latency_s": 5.0, "failed": 0},
                              {f: {"attainment": a, "mean_latency_s": 6.0, "broken": 0.5} for f, a in said.items()}))
    return out


def test_the_agreement_is_the_median_error_and_the_rank_correlation_per_regime():
    a = mr.agreement(rows(), "moving", "attainment")
    assert a["error"] == pytest.approx(0.1) and a["spearman"] == pytest.approx(1.0) and a["runs"] == 12
    assert mr.agreement([r for r in rows() if r.regime == "high"], "forgets", "attainment")["spearman"] < 0
    assert a["error_ci"] == pytest.approx((0.1, 0.1))


def test_the_difference_between_the_planners_is_taken_on_the_same_demand():
    d = mr.differences(rows(), "moving")
    assert d.measured == pytest.approx([-0.02 * k for k in range(6)])
    assert d.said == pytest.approx([-0.022 * k for k in range(6)])


def test_nearer_counts_the_runs_on_which_a_form_misses_by_less():
    assert mr.nearer(rows(), "at_once", "moving") == 12 and mr.nearer(rows(), "moving", "at_once") == 0


def test_the_report_says_that_the_results_were_known():
    text = mr.report(rows())
    assert "after the fact" in text and "nothing was fitted" in text and "| moving |" in text.lower()
    assert "10.0%" in text and text.endswith("\n")
