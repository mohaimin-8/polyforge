"""The short calibration's plan and closed loops, against a fake server (no cluster)."""

from __future__ import annotations

import csv
import gzip
import json
import sys
import threading
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import calibrate_queue as cq  # noqa: E402
import cells  # noqa: E402


QUIET = {"held_mhz": 1200, "samples": 9, "steady_share": 1.0, "min_mhz": 1200, "user_cores": 0.2, "host_cores": 1.4}
USED = {**QUIET, "user_cores": 1.9}


class FakeServer:
    """Answers after `delay_s`; counts how many requests it holds at once."""

    def __init__(self, delay_s: float = 0.01, fail_every: int = 0) -> None:
        self.delay_s, self.fail_every = delay_s, fail_every
        self.now = self.most = self.total = 0
        self.lock = threading.Lock()

    def __call__(self, _nonce: str) -> tuple[float, dict]:
        with self.lock:
            self.now += 1
            self.total += 1
            self.most = max(self.most, self.now)
            fails = self.fail_every and self.total % self.fail_every == 0
        time.sleep(self.delay_s)
        with self.lock:
            self.now -= 1
        if fails:
            raise ConnectionResetError
        return self.delay_s, {"timings": {"prompt_n": 7, "prompt_ms": 1.5, "predicted_n": 3, "predicted_ms": 8.5}}


def test_the_plan_covers_every_pool_pair_of_the_design_and_stays_in_the_budget() -> None:
    points = cq.plan()
    together = {p.pools for p in points if p.kind == "together"}
    assert together == {tuple(x) for x in cells.CATEGORICAL["pools"]}
    assert all(p.pools[0] + 2 * p.pools[1] <= 5 for p in points)
    assert len({p.name for p in points}) == len(points)


def test_every_tier_is_measured_alone_with_each_slot_count_and_full_at_each_of_its_sizes() -> None:
    points = [p for p in cq.plan() if p.kind != "warm"]
    for tier, sizes, index in (("small", {1, 2, 3}, 0), ("mid", {1, 2}, 1)):
        own = [p for p in points if set(p.workers) == {tier}]
        assert sorted(p.workers[tier] for p in own if p.kind in ("alone", "slots")) == [1, 1, 2, 3, 4]
        assert {p.pools[index] for p in own if p.kind == "full"} == sizes
    for p in points:
        if p.kind in ("full", "together"):
            pods = dict(zip(("small", "mid"), p.pools))
            assert all(n == cq.FULL_PER_POD * pods[t] for t, n in p.workers.items())


def test_a_loop_keeps_exactly_its_workers_in_flight(monkeypatch) -> None:
    monkeypatch.setattr(cq, "ALONE_N", 4)
    small, mid = FakeServer(), FakeServer()
    alone = cq.measure(cq.Point("a", "alone", (1, 1), {"small": 1}), {"small": small, "mid": mid})
    assert (len(alone), small.most, mid.total) == (4, 1, 0)
    assert all(b["start_s"] >= a["end_s"] for a, b in zip(alone, alone[1:]))
    both = cq.measure(cq.Point("b", "together", (1, 1), {"small": 3, "mid": 2}, 0.15), {"small": small, "mid": mid})
    assert (small.most, mid.most) == (3, 2)
    assert {r["tier"] for r in both} == {"small", "mid"} and all(r["prompt_n"] == 7 for r in both)


def test_a_failed_request_is_recorded_and_the_loop_goes_on() -> None:
    rows = cq.measure(cq.Point("a", "slots", (1, 1), {"small": 2}, 0.1), {"small": FakeServer(fail_every=3)})
    failed = [r for r in rows if r["error"]]
    assert failed and all(r["error"] == "ConnectionResetError" and "prompt_n" not in r for r in failed)
    assert len(rows) > len(failed) + 2


def test_a_run_prepares_every_point_and_writes_rows_and_facts(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(cq, "ALONE_N", 2)
    points = (cq.Point("a", "alone", (1, 1), {"small": 1}), cq.Point("b", "full", (2, 1), {"small": 4}, 0.05))
    seen: list[str] = []
    cq.run(points, {"small": FakeServer()}, lambda p: seen.append(p.name), tmp_path / "out", {"prompts": 9})
    assert seen == ["a", "b"]
    with gzip.open(tmp_path / "out" / "requests.csv.gz", "rt", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    meta = json.loads((tmp_path / "out" / "meta.json").read_text(encoding="utf-8"))
    assert [p["name"] for p in meta["points"]] == ["a", "b"] and meta["prompts"] == 9
    assert [sum(r["point"] == n for r in rows) for n in "ab"] == [p["requests"] for p in meta["points"]]
    assert meta["points"][0]["window_s"] is None and meta["points"][1]["window_s"] == [cq.SETTLE_S, 0.05]


def test_every_point_records_the_clock_over_its_own_time(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(cq, "ALONE_N", 1)
    points = [cq.Point(n, "alone", (1, 1), {"small": 1}) for n in "ab"]
    spans = []
    meta = cq.run(points, {"small": FakeServer()}, lambda p: None, tmp_path / "out", {},
                  lambda start, end: spans.append((start, end)) or QUIET)
    assert [p["clock"] for p in meta["points"]] == [QUIET, QUIET] and meta["replaced"] == []
    assert [p["started_unix"] for p in meta["points"]] == [s for s, _ in spans] and all(a <= b for a, b in spans)


def test_a_disturbed_loop_is_measured_again_and_only_its_last_attempt_counts(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(cq, "ALONE_N", 2)
    points = [cq.Point(n, "alone", (1, 1), {"small": 1}) for n in "ab"]
    records = iter([USED, QUIET, USED, USED, USED])
    prepared = []
    meta = cq.run(points, {"small": FakeServer()}, lambda p: prepared.append(p.name), tmp_path / "out", {},
                  lambda start, end: next(records))
    assert prepared == list("aabbb")
    assert [p["name"] for p in meta["points"]] == ["a", "b"] and [p["name"] for p in meta["replaced"]] == list("abb")
    assert all("not quiet" in p["problem"] for p in meta["replaced"]) and meta["points"][1]["clock"] == USED
    with gzip.open(tmp_path / "out" / "requests.csv.gz", "rt", encoding="utf-8") as f:
        assert [r["point"] for r in csv.DictReader(f)] == list("aabb")


def test_the_warm_up_is_not_used_and_therefore_never_measured_again(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(cq, "ALONE_N", 1)
    warm = cq.Point("warm", "warm", (1, 1), {"small": 1})
    meta = cq.run([warm], {"small": FakeServer()}, lambda p: None, tmp_path / "out", {}, lambda start, end: USED)
    assert meta["replaced"] == [] and [p["clock"] for p in meta["points"]] == [USED]
    assert cq.trouble(warm, USED) is None and "not quiet" in cq.trouble(cq.plan()[1], USED)


def test_an_existing_calibration_is_never_overwritten(tmp_path) -> None:
    (tmp_path / "meta.json").write_text("{}", encoding="utf-8")
    try:
        cq.main(["--prompts", str(tmp_path / "none.json"), "--out", str(tmp_path)])
    except SystemExit as stop:
        assert "already" in str(stop)
    else:
        raise AssertionError("overwrote a calibration")


def test_points_can_be_repeated_by_name_in_the_order_of_the_plan() -> None:
    assert cq.chosen(None) == cq.plan()
    again = cq.chosen(["mid_alone_last", "warm", "small_alone_last"])
    assert [p.name for p in again] == ["warm", "small_alone_last", "mid_alone_last"]
    with pytest.raises(SystemExit, match="no such point: small_r9"):
        cq.chosen(["warm", "small_r9"])
