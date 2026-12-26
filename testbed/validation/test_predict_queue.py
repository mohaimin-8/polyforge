"""WP11c's predictions on small tables with synthetic vectors (no trace, no LMSYS text)."""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cell_hits  # noqa: E402
import cell_schedules as cs  # noqa: E402
import november  # noqa: E402
import predict_queue as pq  # noqa: E402
import queue_sim as qs  # noqa: E402

N = 40
VEC = np.random.default_rng(0).standard_normal((N, 16)).astype(np.float32)
VEC /= np.linalg.norm(VEC, axis=1, keepdims=True)
DOCS = [hashlib.sha256(str(i).encode()).hexdigest() for i in range(N)]
KEYB = np.full(N, 40)
CELL = {"cell": 3, "pools": [1, 1], "cache": "small"}
KNOB = {"t00": 1, "t01": 1}


def plant(l0: float = 2.0, gamma: float = 0.0, sizes: tuple[float, ...] = (1.0,)) -> qs.Plant:
    return qs.Plant({"small": qs.Tier(l0, 0.3, 1, sizes), "mid": qs.Tier(l0, 0.3, 2, sizes)}, gamma)


def table_of(*rows: tuple[float, str, int]) -> list[dict]:
    return [{"seq": i, "t": t, "tenant": tenant, "warmup": t < cs.WARMUP_S, "vector_row": row, "prompt_bytes": 9}
            for i, (t, tenant, row) in enumerate(rows)]


def cache_of(table, knob=KNOB) -> pq.CellCache:
    return pq.CellCache(table, VEC, DOCS, KEYB, knob)


def test_the_cache_inside_the_run_agrees_with_the_replay_that_wp11_used():
    rng = np.random.default_rng(2)
    times = np.sort(rng.uniform(0, 600, 120))
    table = table_of(*[(float(t), "t00" if u < 0.6 else "t01", int(r))
                       for t, u, r in zip(times, rng.random(120), rng.integers(0, 12, 120))])
    requests = pq.requests_of(table, plant(), np.random.default_rng(0))
    latency, hits = qs.simulate(requests, {"small": 1, "mid": 1}, plant(), rng, cache_of(table).empty())
    assert 20 < sum(hits) < 120
    delays = {(r["tenant"], r["t"]): x for r, x in zip(table, latency)}
    replayed = []
    for tenant in KNOB:                                     # every answer stored after the delay it had in the run
        own = [r for r in table if r["tenant"] == tenant]
        cell = pq.CellCache(own, VEC, DOCS, KEYB, KNOB).empty()
        events = sorted([(r["t"], 1, j) for j, r in enumerate(own)] +
                        [(r["t"] + delays[(tenant, r["t"])], 0, j) for j, r in enumerate(own)
                         if not hits[table.index(r)]])
        got = [False] * len(own)
        for now, lookup, j in events:
            if lookup:
                got[j] = cell.hit(j, now)
            else:
                cell.store(j, now)
        replayed += [(tenant, r["t"], g) for r, g in zip(own, got)]
    assert sorted(replayed) == sorted((r["tenant"], r["t"], h) for r, h in zip(table, hits))


def test_a_repeat_is_a_hit_unless_the_cache_is_off():
    table = table_of((130.0, "t00", 0), (150.0, "t00", 0), (150.0, "t01", 0))
    requests = pq.requests_of(table, plant(), np.random.default_rng(0))
    pods = {"small": 1, "mid": 1}
    on = qs.simulate(requests, pods, plant(), np.random.default_rng(0), cache_of(table).empty())
    off = qs.simulate(requests, pods, plant(), np.random.default_rng(0), cache_of(table, {"t00": 0, "t01": 0}).empty())
    assert (on[1], off[1]) == ([False, True, False], [False] * 3)


def test_metrics_leave_the_warm_up_out_and_count_a_timeout_as_a_miss():
    table = table_of((5.0, "t00", 0), (130.0, "t00", 1), (140.0, "t00", 2), (150.0, "t01", 3), (160.0, "t01", 4))
    m = pq.run_metrics([99.0, 4.0, math.inf, 12.0, 0.003], [False, False, False, False, True], table, slo_s=9.0)
    assert m["attainment"] == 0.5 and m["throughput_rps"] == 3 / 480
    assert m["mean_latency_s"] == pytest.approx(16.003 / 3) and m["hit_rate"] == pytest.approx(1 / 3)


def test_predictions_are_seeded_and_the_shared_host_costs_attainment():
    rng = np.random.default_rng(1)
    table = table_of(*[(float(t), "t00" if k % 2 else "t01", k % N)
                       for k, t in enumerate(np.sort(rng.uniform(0, 600, 300)))])
    sizes = tuple(rng.lognormal(-0.125, 0.5, 50))
    shared, apart = plant(3.0, -0.25, sizes), plant(3.0, 0.0, sizes)
    cache = cache_of(table, {"t00": 0, "t01": 0})
    one, again, other = (pq.by_requests(CELL, table, p, cache, 9.7, 8) for p in (shared, shared, apart))
    assert one == again and one["attainment"] < other["attainment"] - 0.05
    assert one["attainment_sd_between_runs"] > 0


def test_the_step_form_uses_the_replayed_hits_and_gives_the_same_metrics():
    rng = np.random.default_rng(4)
    times = np.sort(rng.uniform(0, 600, 60))
    table = table_of(*[(float(t), "t00", int(k)) for t, k in zip(times, rng.integers(0, 8, 60))])
    replay = pq.HitReplay(VEC, DOCS, KEYB, KNOB)
    m = pq.by_steps(CELL, table, plant(), replay, 9.7)
    assert set(m) == set(pq.METRICS)
    n = sum(not r["warmup"] for r in table)
    assert m["throughput_rps"] == pytest.approx(n / 480) and 0.7 < m["hit_rate"] < 1.0
    assert m["attainment"] == pytest.approx(1.0) and m["mean_latency_s"] < 1.0


def test_step_metrics_of_known_slices():
    p = plant(sizes=(1.0, 1.0))                                     # no spread: a slice is on time or not
    slices = [qs.Slice("small", 5.0, 9.0, 0.0, 2.0), qs.Slice("small", 200.0, 3.0, 1.0, 2.0),
              qs.Slice("small", 210.0, 2.0, 20.0, 2.0), qs.Slice("mid", 210.0, 1.0, 118.5, 2.0)]
    m = pq.step_metrics(slices, 4.0, p, slo_s=9.0)
    assert m["attainment"] == pytest.approx(7 / 10) and m["throughput_rps"] == pytest.approx(9 / 480)
    assert m["mean_latency_s"] == pytest.approx((4 * qs.HIT_S + 3 * 3.0 + 2 * 22.0) / 9)
    assert m["p95_latency_s"] == pytest.approx(22.0, abs=0.01) and m["hit_rate"] == pytest.approx(4 / 9)


def test_the_two_forms_agree_on_a_quiet_cell():
    rng = np.random.default_rng(6)
    table = table_of(*[(float(t), "t00", k % N) for k, t in enumerate(np.sort(rng.uniform(0, 600, 60)))])
    p = plant()
    off = {"t00": 0, "t01": 0}
    a = pq.by_requests(CELL, table, p, cache_of(table, off), 9.7, 3)
    b = pq.by_steps(CELL, table, p, pq.HitReplay(VEC, DOCS, KEYB, off), 9.7)
    assert a["attainment"] == pytest.approx(b["attainment"], abs=0.05)
    assert a["mean_latency_s"] == pytest.approx(b["mean_latency_s"], rel=0.2)


def test_cost_is_pods_times_cores_times_price():
    assert pq.cost_usd({"pools": [3, 1]}) == pytest.approx(5 * pq.PRICE_CORE_HR * 480 / 3600)
    assert cell_hits.DEFAULT_THRESHOLD == 0.95


def test_a_cell_is_predicted_from_its_table_and_one_without_scored_requests_is_named(monkeypatch, tmp_path):
    pd.DataFrame({"doc": DOCS, "key_bytes": KEYB}).to_parquet(tmp_path / "x.meta.parquet")
    np.save(tmp_path / "x.f32.npy", VEC)
    monkeypatch.setattr(cs, "wp6_meta_path", lambda: tmp_path / "x.meta.parquet")
    parameters = tmp_path / "parameters.json"
    parameters.write_text(json.dumps(november.parameters()), encoding="utf-8")
    for cell, rows in ((3, [(5.0, "t00", 0), (150.0, "t00", 1), (300.0, "t01", 2)]), (4, [(5.0, "t00", 0)])):
        table = [{**r, "warmup": int(r["warmup"])} for r in table_of(*rows)]
        cs.write_table(tmp_path / f"cell{cell:02d}.csv.gz", table)
    full = pq.predict_cell(CELL, tmp_path, parameters, replications=3)
    empty = pq.predict_cell({**CELL, "cell": 4}, tmp_path, parameters, replications=3)
    assert full["requests"] == 2 and full["slo_ms"] == november.SLO_MS
    for form in (full, full["steps"], full["apart"]):
        assert 0.0 <= form["attainment"] <= 1.0 and form["throughput_rps"] == pytest.approx(2 / 480, rel=0.01)
    assert set(empty) == {"cell", "slo_ms", "scored_s", "requests", "cost"} and empty["requests"] == 0
