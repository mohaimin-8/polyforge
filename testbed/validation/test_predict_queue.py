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

import batch_sim as bs  # noqa: E402
import cell_hits  # noqa: E402
import cell_schedules as cs  # noqa: E402
import november  # noqa: E402
import predict_queue as pq  # noqa: E402
import prompt_tokens  # noqa: E402
import queue_fit  # noqa: E402
import queue_sim as qs  # noqa: E402

N = 40
VEC = np.random.default_rng(0).standard_normal((N, 16)).astype(np.float32)
VEC /= np.linalg.norm(VEC, axis=1, keepdims=True)
DOCS = [hashlib.sha256(str(i).encode()).hexdigest() for i in range(N)]
KEYB = np.full(N, 40)
CELL = {"cell": 3, "pools": [1, 1], "cache": "small"}
KNOB = {"t00": 1, "t01": 1}
TOKENS = {i: 40 + 3 * i for i in range(N)}
ANSWERS = {"small": [48, 48, 20], "mid": [48, 30]}


def plant(l0: float = 2.0, gamma: float = 0.0, sizes: tuple[float, ...] = (1.0,)) -> qs.Plant:
    return qs.Plant({"small": qs.Tier(l0, 0.3, 1, sizes), "mid": qs.Tier(l0, 0.3, 2, sizes)}, gamma)


def host(gamma: float = 0.0, slow: float = 1.0) -> bs.Host:
    steps = tuple(slow * (0.03 + 0.015 * k) for k in range(1, qs.SLOTS + 1))
    small, mid = (bs.Costs(steps, 0.012 * slow, 0.0, cores) for cores in (1, 2))
    return bs.Host({"small": small, "mid": mid}, gamma)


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


def test_every_request_brings_its_own_prompt_and_an_answer_of_the_calibration():
    table = table_of((130.0, "t00", 0), (150.0, "t00", 7), (150.0, "t01", 39))
    drawn = [pq.asks_of(table, TOKENS, ANSWERS, np.random.default_rng(k)) for k in range(30)]
    assert {tuple(a.prompt for a in asks) for asks in drawn} == {(40, 61, 157)}
    assert {a.answer for asks in drawn for a in asks[:2]} == {48, 20} and {asks[2].answer for asks in drawn} == {48, 30}
    assert [(a.t, a.tier) for a in drawn[0]] == [(130.0, "small"), (150.0, "small"), (150.0, "mid")]


def test_the_primary_is_seeded_and_the_shared_host_and_longer_prompts_cost_attainment():
    rng = np.random.default_rng(1)
    table = table_of(*[(float(t), "t00" if k % 2 else "t01", k % N)
                       for k, t in enumerate(np.sort(rng.uniform(0, 600, 300)))])
    cache = cache_of(table, {"t00": 0, "t01": 0})

    def attained(h: bs.Host, tokens: dict[int, int]) -> dict:
        return pq.by_batches(CELL, table, h, tokens, ANSWERS, cache, 9.7, 8)
    longer = {k: 2 * v for k, v in TOKENS.items()}
    shared, again, apart, wordy = (attained(*x) for x in ((host(-0.25), TOKENS), (host(-0.25), TOKENS),
                                                          (host(), TOKENS), (host(-0.25), longer)))
    assert shared == again and shared["attainment_sd_between_runs"] > 0
    assert wordy["attainment"] + 0.05 < shared["attainment"] < apart["attainment"] - 0.05


def test_the_step_form_takes_the_mean_work_of_the_cells_own_prompts():
    fitted = november.parameters()
    whole = queue_fit.plant(fitted)
    table = table_of((130.0, "t00", 0), (150.0, "t00", 10))
    short, long = (pq.with_own_prompts(whole, fitted, table, {k: v * m for k, v in TOKENS.items()}) for m in (1, 3))
    line, answers = fitted["tiers"]["small"]["line"], fitted["tiers"]["small"]["answers"]
    assert short.tiers["small"].l0_s == pytest.approx(
        line["intercept_s"] + 55 * line["per_prompt_token_s"] + np.mean(answers) * line["per_answer_token_s"])
    assert long.tiers["small"].l0_s - short.tiers["small"].l0_s == pytest.approx(110 * line["per_prompt_token_s"])
    assert short.tiers["mid"] == whole.tiers["mid"] and short.gamma == whole.gamma    # no request there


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
    prompt_tokens.write(tmp_path / "tokens.csv.gz", TOKENS)
    full = pq.predict_cell(CELL, tmp_path, parameters, tmp_path / "tokens.csv.gz", replications=3)
    empty = pq.predict_cell({**CELL, "cell": 4}, tmp_path, parameters, tmp_path / "tokens.csv.gz", replications=3)
    assert full["requests"] == 2 and full["slo_ms"] == november.SLO_MS
    for form in (full, full["steps"], full["apart"], full["requests_drawn"]):
        assert 0.0 <= form["attainment"] <= 1.0 and form["throughput_rps"] == pytest.approx(2 / 480, rel=0.01)
    assert set(empty) == {"cell", "slo_ms", "scored_s", "requests", "cost"} and empty["requests"] == 0
