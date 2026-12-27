"""The open loop with few threads offers load_curve.py's arrivals, on time."""

from __future__ import annotations

import random
import statistics
import sys
import threading
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
TESTBED = HERE.parents[1]
sys.path[:0] = [str(HERE), str(TESTBED / "measure"), str(TESTBED / "hvpa" / "measure")]

import cpu_curve  # noqa: E402
import due_arrivals  # noqa: E402
import load_curve  # noqa: E402

RATE, SECONDS, SERVICE_S = 400.0, 1.5, 0.01


def level(seed: int = 5) -> tuple[list[dict], int]:
    """One open-loop level against a service of SERVICE_S: its records, and the most threads alive at once."""
    alive, lock = [], threading.Lock()

    def post(_path: str, _payload: dict, _timeout: float) -> tuple[float, dict]:
        with lock:
            alive.append(threading.active_count())
        time.sleep(SERVICE_S)
        return SERVICE_S, {}

    rec = load_curve.Recorder()
    before = threading.active_count()
    load_curve.Protocol(post, 1, rec).open_loop(1.0, RATE, SECONDS, random.Random(seed), 0)
    return sorted(rec.rows, key=lambda r: r["seq"]), max(alive) - before


def test_the_same_arrivals_with_a_fraction_of_the_threads(monkeypatch):
    then, many = level()
    monkeypatch.setattr(load_curve, "ThreadPoolExecutor", due_arrivals.DuePool)
    now, few = level()
    assert [r["scheduled_s"] for r in now] == pytest.approx([r["scheduled_s"] for r in then])
    assert len(now) > 0.8 * RATE * SECONDS and not any(r["error"] for r in now)
    assert few < 0.3 * many
    assert statistics.median(r["latency_s"] for r in now) == pytest.approx(SERVICE_S, abs=0.02)


def test_the_closed_loop_starts_all_its_workers_at_once():
    with due_arrivals.DuePool(max_workers=8) as pool:
        began = time.perf_counter()
        assert list(pool.map(lambda worker: worker, range(8))) == list(range(8))
    assert time.perf_counter() - began < 0.5


def test_the_job_runs_cpu_curve_with_this_pool(monkeypatch):
    seen = []
    monkeypatch.setattr(load_curve, "ThreadPoolExecutor", load_curve.ThreadPoolExecutor)
    monkeypatch.setattr(cpu_curve, "main", lambda argv: seen.append((argv, load_curve.ThreadPoolExecutor)) or 0)
    assert due_arrivals.main(["--cpu", "2"]) == 0
    assert seen == [(["--cpu", "2"], due_arrivals.DuePool)]
