"""The WP11 orchestrator's pure parts: the run order, the waits, the k6 lag read."""

from __future__ import annotations

import argparse
import contextlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Iterator

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import host_clock  # noqa: E402
import run_cells  # noqa: E402


def test_each_round_runs_every_cell_once_in_its_own_order():
    order = run_cells.run_order(range(20))
    assert len(order) == 60
    rounds = [[c for c, r in order if r == k] for k in range(3)]
    assert all(sorted(r) == list(range(20)) for r in rounds)
    assert rounds[0] != rounds[1] != rounds[2]
    assert order == run_cells.run_order(range(20))  # seeded


def test_quiet_needs_two_idle_readings_in_a_row():
    readings = iter([2.0, 0.0, 1.0, 0.0, 0.0])
    calls = []

    def query(promql, at):
        calls.append(promql)
        return [{"value": [at, str(next(readings))]}]

    run_cells.wait_quiet(query, sleep=lambda s: None)
    assert len(calls) == 5 and "requests_deferred" in calls[0]


def test_quiet_refuses_a_missing_series():
    with pytest.raises(RuntimeError, match="no series"):
        run_cells.wait_quiet(lambda promql, at: [], sleep=lambda s: None)


class FakeActuator:
    def __init__(self, states):
        self.states = iter(states)

    def current(self):
        return next(self.states)


def test_ready_waits_until_every_tier_is_ready():
    act = FakeActuator([{"small": (2, 1), "mid": (1, 1)}, {"small": (2, 2), "mid": (1, 1)}])
    run_cells.wait_ready(act, sleep=lambda s: None)


def test_lag_is_read_from_either_summary_layout(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"metrics": {"wp10_schedule_lag": {"p(99)": 12.5}}}))
    assert run_cells.k6_lag_p99(p) == 12.5
    p.write_text(json.dumps({"metrics": {"wp10_schedule_lag": {"values": {"p(99)": 7.0}}}}))
    assert run_cells.k6_lag_p99(p) == 7.0


def test_k6_never_reports_usage_and_does_not_abort_on_failures():
    assert run_cells.K6_ENV["K6_NO_USAGE_REPORT"] == "true" and run_cells.K6_ENV["ABORT_ON_FAIL"] == "false"


def test_a_missing_prediction_file_refuses_to_run(tmp_path):
    with pytest.raises((SystemExit, ValueError)):
        run_cells.predictions_committed(run_cells.REPO / "testbed" / "validation" / "no_such_file.json")


def test_a_missing_k6_summary_reads_as_infinite_lag(tmp_path):
    assert run_cells.k6_lag_p99(tmp_path / "absent.json") == float("inf")
    (tmp_path / "bad.json").write_text("{not json")
    assert run_cells.k6_lag_p99(tmp_path / "bad.json") == float("inf")


def test_the_gateway_must_answer_several_times_in_a_row():
    answers = iter([OSError("closed"), 200, 503, 200, 200, 200])

    def get(url):
        a = next(answers)
        if isinstance(a, Exception):
            raise a
        return a

    run_cells.gateway_answers(get=get, sleep=lambda s: None)
    with pytest.raises(RuntimeError, match="did not answer"):
        run_cells.gateway_answers(get=lambda u: 503, sleep=lambda s: None, timeout_s=0.0)


class FlakyActuator:
    def __init__(self, failures):
        self.failures, self.calls = failures, 0

    def apply(self, decision):
        self.calls += 1
        errs = ["t00: Remote end closed connection"] if self.calls <= self.failures else []
        return {"knobs": {"t00": {"ok": not errs}}, "errors": errs}


def test_posture_is_retried_after_connection_errors():
    pins = {"pins": {"t00": "small"}, "cache_knob_mb": {"t00": 1}}
    ok = run_cells.set_posture(FlakyActuator(2), pins, sleep=lambda s: None)
    assert ok["errors"] == [] and ok["attempts"] == 3
    bad = run_cells.set_posture(FlakyActuator(99), pins, sleep=lambda s: None)
    assert bad["errors"] and bad["attempts"] == run_cells.POSTURE_ATTEMPTS


def test_a_run_is_a_measurement_only_on_the_mains_at_both_ends():
    assert run_cells.power_problem({"ac_power": True, "ac_power_end": True}) is None
    assert run_cells.power_problem({"ac_power": None, "ac_power_end": None}) is None
    assert "not on AC power" in run_cells.power_problem({"ac_power": True, "ac_power_end": False})
    assert "not on AC power" in run_cells.power_problem({"ac_power": False, "ac_power_end": True})


def test_the_redo_pass_reruns_invalid_and_off_mains_runs_and_skips_measurements():
    ok = {"complete": True, "valid": True, "ac_power": True, "ac_power_end": True}
    battery = {**ok, "ac_power_end": False}
    bad = {**ok, "valid": False}
    for prev in (ok, battery, bad):
        assert run_cells.should_skip(prev, redo_invalid=False)          # the first pass never repeats a run
    assert run_cells.should_skip(ok, redo_invalid=True)
    assert not run_cells.should_skip(battery, redo_invalid=True) and not run_cells.should_skip(bad, redo_invalid=True)
    assert not run_cells.should_skip({"complete": False}, redo_invalid=False)


def test_a_redone_run_keeps_its_earlier_record_outside_the_scored_globs(tmp_path):
    run = tmp_path / "cell03" / "run0"
    run.mkdir(parents=True)
    (run / "run.json").write_text("{}")
    first = run_cells.keep_replaced(run)
    run.mkdir()
    second = run_cells.keep_replaced(run)
    assert first == tmp_path / "cell03" / "replaced" / "run0.1" and second.name == "run0.2"
    assert (first / "run.json").exists() and not run.exists()
    assert [p.name for p in (tmp_path / "cell03").glob("run*")] == []


class FakeWatch:
    """host_clock.Watch with samples of its own: 1,200 MHz up to t = 100 s, 1,400 MHz after it."""

    def __init__(self, path: Path) -> None:
        self.samples = [host_clock.Sample(float(t), 1200 if t <= 100 else 1400, 8.9, 68.0, 1.4, 0.2)
                        for t in range(0, 200, 5)]

    def __enter__(self) -> "FakeWatch":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def between(self, start: float, end: float) -> list[host_clock.Sample]:
        return [s for s in self.samples if start <= s.unix <= end]


def test_a_campaign_holds_the_clock_and_says_how_it_was_in_each_run(monkeypatch, tmp_path):
    limits = []

    @contextlib.contextmanager
    def held(mhz: int) -> Iterator[None]:
        limits.append(mhz)
        yield
        limits.append(host_clock.NO_LIMIT)

    monkeypatch.setattr(host_clock, "held", held)
    monkeypatch.setattr(host_clock, "Watch", FakeWatch)
    with run_cells.steady_clock(tmp_path / "clock.csv") as clock:
        assert limits == [host_clock.HELD_MHZ]
        steady, left = clock(0.0, 100.0), clock(80.0, 180.0)
    assert limits == [host_clock.HELD_MHZ, host_clock.NO_LIMIT]
    assert host_clock.problem(steady) is None and "left 1200 MHz" in host_clock.problem(left)


@pytest.fixture
def quiet_testbed(monkeypatch, tmp_path) -> dict:
    """run_one's arguments, with a testbed on which every step succeeds."""
    def k6(command: list[str], **_: object) -> int:
        Path(command[command.index("--out") + 1].removeprefix("csv=")).write_bytes(b"")
        return 0

    class Actuator:
        def apply(self, decision: object) -> dict:
            return {"applied": {"small": 2, "mid": 1}}

    monkeypatch.setattr(run_cells, "wait_ready", lambda actuator: 1.0)
    monkeypatch.setattr(run_cells, "fresh_gateway", lambda: 1.0)
    monkeypatch.setattr(run_cells, "set_posture", lambda actuator, pins: {"knobs": {}, "errors": [], "attempts": 1})
    monkeypatch.setattr(run_cells, "wait_quiet", lambda query: 1.0)
    monkeypatch.setattr(run_cells, "on_ac_power", lambda: True)
    monkeypatch.setattr(run_cells, "k6_lag_p99", lambda path: 3.0)
    monkeypatch.setattr(subprocess, "call", k6)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))
    (tmp_path / "pins.json").write_text("{}", encoding="utf-8")
    return {"cell": {"cell": 4, "pools": [2, 1]}, "run": 0, "schedule_dir": tmp_path, "tokens": tmp_path / "t.json",
            "out": tmp_path / "run0", "actuator": Actuator(), "slo_ms": 31000.0, "commit": "c0", "order": 0}


def test_a_run_whose_clock_left_the_limit_is_no_measurement(quiet_testbed):
    def record(*clocks: float) -> dict:
        samples = [host_clock.Sample(5.0 * i, mhz, 8.9, 68.0, 1.4, 0.2) for i, mhz in enumerate(clocks)]
        return host_clock.summary(samples, host_clock.HELD_MHZ)

    steady = run_cells.run_one(**quiet_testbed, clock=lambda start, end: record(1200, 1200))
    assert steady["valid"] and steady["clock"]["mean_mhz"] == 1200
    left = run_cells.run_one(**quiet_testbed, clock=lambda start, end: record(1200, 900))
    assert not left["valid"] and "left 1200 MHz" in left["problems"][0]
    assert json.loads((quiet_testbed["out"] / "run.json").read_text(encoding="utf-8")) == left


def test_a_campaign_without_a_held_clock_judges_runs_as_before(quiet_testbed):
    rec = run_cells.run_one(**quiet_testbed)
    assert rec["valid"] and rec["clock"] is None and rec["problems"] == []


def test_a_failed_run_does_not_end_the_campaign_and_a_finished_one_is_kept(monkeypatch, tmp_path):
    ran = []

    def run_one(cell: dict, run: int, schedules: Path, tokens: Path, out: Path, actuator: object, slo_ms: float,
                commit: str, order: int, clock: run_cells.ClockOf) -> dict:
        ran.append((cell["cell"], run, slo_ms, clock(0.0, 1.0)))
        if cell["cell"] == 2:
            raise RuntimeError("kubectl: timed out")
        return {"k6_exit": 0, "lag_p99_ms": 1.0, "valid": True, "problems": []}

    monkeypatch.setattr(run_cells, "run_one", run_one)
    finished = tmp_path / "cell01" / "run0" / "run.json"
    finished.parent.mkdir(parents=True)
    finished.write_text(json.dumps({"complete": True, "valid": True}), encoding="utf-8")
    cells = {c: {"cell": c} for c in (1, 2, 3)}
    args = argparse.Namespace(out=tmp_path, redo_invalid=False, schedules=tmp_path, tokens=tmp_path / "t.json")
    run_cells.run_all([(1, 0), (2, 0), (3, 0)], cells, {c: {"slo_ms": 31000.0} for c in cells}, args, None, "c0",
                      lambda start, end: {"samples": 0})
    assert ran == [(2, 0, 31000.0, {"samples": 0}), (3, 0, 31000.0, {"samples": 0})]
    failed = json.loads((tmp_path / "cell02" / "run0" / "run.json").read_text(encoding="utf-8"))
    assert failed["complete"] and not failed["valid"] and "kubectl: timed out" in failed["problems"][0]
