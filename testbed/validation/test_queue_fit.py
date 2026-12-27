"""The parameter fit gives back the parameters of loops that were made from known ones."""

from __future__ import annotations

import csv
import dataclasses
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import calibrate_queue as cq  # noqa: E402
import cell_schedules as cs  # noqa: E402
import queue_fit as qf  # noqa: E402
import queue_sim as qs  # noqa: E402

THETA, GAMMA = {"small": 0.25, "mid": 0.4}, -0.22
SHARE = {"small": 0.4, "mid": 0.6}
LINE = {"small": (0.05, 0.011, 0.05), "mid": (0.08, 0.017, 0.065)}


def loop_rows(point: cq.Point, rng: np.random.Generator, batches: bool = False) -> list[dict]:
    """The rows of a closed loop whose pods keep all their slots busy at the laws' speed, that of the crowd or that
    of the batches."""
    pods = dict(zip(("small", "mid"), point.pools))
    rows = []
    for tier, workers in point.workers.items():
        k = min(qs.SLOTS, workers // pods[tier])
        others = sum(qs.CORES[t] * pods[t] for t in point.workers) - qs.CORES[tier]
        each = 1.0 if point.kind == "alone" else k ** (THETA[tier] - 1) * math.exp(GAMMA * others)
        for slot in range(k * pods[tier]):
            now, i = 0.0, 0
            while (i < cq.ALONE_N) if point.seconds is None else (now < point.seconds):
                p, a = int(rng.integers(5, 90)), int(rng.integers(4, 49))      # short enough for either law
                service = (LINE[tier][0] + LINE[tier][1] * p + LINE[tier][2] * a) / each
                if batches:
                    own = LINE[tier][2] * a * (SHARE[tier] + (1 - SHARE[tier]) / k)
                    service = k * (LINE[tier][0] + LINE[tier][1] * p + own) / math.exp(GAMMA * others)
                now, i = now + service, i + 1
                rows.append({"point": point.name, "tier": tier, "worker": slot, "i": i, "start_s": now - service,
                             "end_s": now, "prompt_n": p, "prompt_ms": 400 * service, "predicted_n": a,
                             "predicted_ms": 600 * service, "error": ""})
    return rows


@pytest.fixture(scope="module")
def calibration(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("cal")
    rng = np.random.default_rng(0)
    points = cq.plan()
    cq.write_rows(out / "requests.csv.gz", [r for p in points for r in loop_rows(p, rng)])
    meta = {"started": "a", "finished": "b", "points": [cq.describe(p) for p in points]}
    (out / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return out


def test_the_capacity_of_every_full_pool_is_written_where_the_schedules_look_for_it(calibration, tmp_path):
    p = qf.fit(*qf.read_calibration(calibration))
    qf.write_capacities(p, tmp_path)
    assert sorted(x.name for x in tmp_path.iterdir()) == ["mid_r1", "mid_r2", "small_r1", "small_r2", "small_r3"]
    for tier, pods in (("small", 3), ("mid", 2)):
        others = (pods - 1) * qs.CORES[tier]
        rate = pods * qs.SLOTS ** THETA[tier] * math.exp(GAMMA * others) / p["tiers"][tier]["l0_s"]
        assert cs.capacity(tmp_path, tier, pods) == pytest.approx(rate, rel=0.01)


def test_the_report_says_how_steady_the_clock_was(calibration):
    rows, meta = qf.read_calibration(calibration)
    clock = {"held_mhz": 1200, "samples": 9, "mean_mhz": 1207.4, "mean_watt": 8.9}
    held = {**meta, "points": [{**p, "clock": clock} for p in meta["points"]]}
    p = qf.fit(rows, meta)
    assert "held at 1200 MHz. Its mean over a loop lay between 1207 and 1207 MHz" in qf.report(p, held)
    assert "clock" not in qf.report(p, meta)


def test_the_fit_recovers_the_laws_and_the_lone_line(calibration):
    p = qf.fit(*qf.read_calibration(calibration))
    assert p["gamma"] == pytest.approx(GAMMA, abs=1e-3)
    for tier in ("small", "mid"):
        got = p["tiers"][tier]
        assert got["theta"] == pytest.approx(THETA[tier], abs=2e-3)
        assert got["line"]["per_prompt_token_s"] == pytest.approx(LINE[tier][1], rel=1e-3)
        assert got["line"]["r2"] == pytest.approx(1.0)
        assert np.mean(got["sizes"]) == pytest.approx(1.0, abs=1e-6)
        assert len(got["sizes"]) > got["line"]["requests"] == 2 * cq.ALONE_N
    assert p["residual_sd"] < 1e-3
    assert len(p["loops"]) == 6 + 5 + 2 * 4


def test_the_batch_law_comes_back_from_loops_that_follow_it():
    rng, points = np.random.default_rng(3), cq.plan()
    rows = [qf.Served(r["point"], r["tier"], r["start_s"], r["end_s"], r["prompt_n"], r["predicted_n"],
                      (r["prompt_ms"] + r["predicted_ms"]) / 1000) for p in points for r in loop_rows(p, rng, True)]
    p = qf.fit(rows, {"points": [cq.describe(x) for x in points]})
    for tier, share in SHARE.items():
        line = {str(k): 1 + share * (k - 1) for k in (2, 3, 4)}
        assert p["batches"]["steps"][tier] == pytest.approx(line, rel=0.03)
    assert p["batches"]["gamma"] == pytest.approx(GAMMA, abs=5e-3) and p["batches"]["residual_sd"] < 0.01
    host = qf.host(p)
    assert host.gamma == p["batches"]["gamma"] and host.tiers["mid"].cores == 2
    assert host.tiers["small"].steps_s == pytest.approx([0.05 * (1 + 0.4 * k) for k in range(4)], rel=0.03)
    text = qf.report(p, {"points": [], "started": "a", "finished": "b"})
    assert "| tier | 1 under way (se) | 2 under way (se) |" in text and "| small | 50.0 | " in text
    assert set(p["tiers"]["small"]["answers"]) <= set(range(4, 49))


def test_a_slower_loop_of_single_requests_shows_in_the_table_of_them(calibration):
    rows, meta = qf.read_calibration(calibration)
    slower = [dataclasses.replace(r, start_s=1.1 * r.start_s, end_s=1.1 * r.end_s) if r.point == "mid_alone_last" else r
              for r in rows]
    alone = {m["point"]: m for m in qf.fit(slower, meta)["alone"]}
    assert set(alone) == {f"{t}_alone_{n}" for t in ("small", "mid") for n in ("first", "last")}
    assert alone["small_alone_first"]["speed"] == pytest.approx(1.0) and alone["small_alone_last"]["requests"] == 30
    ratio = alone["mid_alone_first"]["speed"] / alone["mid_alone_last"]["speed"]
    assert ratio == pytest.approx(1.1, abs=0.02)
    assert "mid_alone_last 0.9" in qf.report(qf.fit(slower, meta), meta)


def test_the_warm_up_loop_is_not_used(calibration, tmp_path):
    rows, meta = qf.read_calibration(calibration)
    without = [r for r in rows if r.point != "warm"]
    assert len(without) < len(rows)
    assert qf.fit(rows, meta) == qf.fit(without, meta)


def test_a_loop_that_was_measured_again_replaces_the_first(calibration, tmp_path):
    points = [p for p in cq.plan() if p.name in ("warm", "mid_slots_4", "small_r1")]
    rows = [r for p in points for r in loop_rows(p, np.random.default_rng(1))]
    cq.write_rows(tmp_path / "requests.csv.gz", rows)
    meta = {"started": "c", "finished": "d", "points": [{**cq.describe(p), "took_s": 7.0} for p in points]}
    (tmp_path / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    first, before = qf.read_calibration(calibration)
    both, after = qf.with_repeats(calibration, tmp_path)
    again = ("mid_slots_4", "small_r1")
    assert [r for r in both if r.point not in again] == [r for r in first if r.point not in again]
    assert [r for r in both if r.point in again] == [r for r in qf.read_calibration(tmp_path)[0] if r.point in again]
    assert [p["name"] for p in after["points"]] == [p["name"] for p in before["points"]]
    assert {p["name"] for p in after["points"] if p.get("took_s") == 7.0} == set(again)
    assert "Measured again" in qf.report(qf.fit(both, after), after)
    assert "Measured again" not in qf.report(qf.fit(first, before), before)
    assert qf.with_repeats(calibration, None) == (first, before)


def test_failed_requests_are_left_out(calibration, tmp_path):
    rows = list(csv.DictReader(qf.gzip.open(calibration / "requests.csv.gz", "rt", encoding="utf-8")))
    empty = dict.fromkeys(("prompt_n", "prompt_ms", "predicted_n", "predicted_ms"), "")
    failed = {**rows[0], **empty, "error": "TimeoutError"}
    cq.write_rows(tmp_path / "requests.csv.gz", [*rows, failed])
    (tmp_path / "meta.json").write_text((calibration / "meta.json").read_text(encoding="utf-8"), encoding="utf-8")
    assert len(qf.read_calibration(tmp_path)[0]) == len(rows)


def test_speed_counts_a_request_for_the_part_of_its_service_inside_the_window():
    r = qf.Served("p", "small", start_s=0.0, end_s=30.0, prompt=100, answer=0, service_s=20.0)   # served 10 to 30
    line = (0.0, 0.05, 0.0)                                                                       # 5 lone seconds
    assert qf.speed([r], line, (20.0, 40.0), pods=1) == pytest.approx(5.0 * 0.5 / 20.0)
    assert qf.speed([r], line, (20.0, 40.0), pods=2) == pytest.approx(5.0 * 0.5 / 20.0 / 2)
    assert qf.speed([r], line, (30.0, 40.0), pods=1) == 0.0


def test_the_written_parameters_load_as_a_plant(calibration):
    assert qf.main(["--calibration", str(calibration)]) == 0
    plant = qf.load_plant(calibration / "parameters.json")
    assert plant.tiers["mid"].cores == 2 and plant.gamma == pytest.approx(GAMMA, abs=1e-3)
    assert plant.tiers["small"].sigma > 0.3
    text = (calibration / "CALIBRATION.md").read_text(encoding="utf-8")
    assert "| together_3_1 | small | 4 | 4 |" in text and "| mid_r2 | mid | 4 | 2 |" in text
