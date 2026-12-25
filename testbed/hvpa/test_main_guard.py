"""WP17 main runs' guard: nothing starts on a cluster that is down, on battery, or still under an old load."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import live  # noqa: E402
import main_guard as guard  # noqa: E402
import main_runs  # noqa: E402
import pilot  # noqa: E402

VALID = {"k6_job": "succeeded", "k6": {"requests": 1000, "attainment": 1.0},
         "watch": {"cost": 1.0, "max_gap_s": 10.0}, "power": {"start": True, "end": True}}


class Clock:
    """Time that passes only when the guard sleeps."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def deployment(namespace: str, name: str, want: int = 1, have: int = 1) -> dict:
    return {"metadata": {"namespace": namespace, "name": name}, "spec": {"replicas": want},
            "status": {"availableReplicas": have}}


def job(name: str, status: dict) -> dict:
    return {"metadata": {"name": name}, "status": status}


def reference(tmp_path: Path, monkeypatch) -> None:
    """The host has been compared with the calibrated one."""
    monkeypatch.setattr(guard.host_speed, "REFERENCE", tmp_path / "host_speed.json")
    guard.host_speed.REFERENCE.write_text('{"hash_mb_s": 1.0}', encoding="utf-8")


def fast() -> str:
    """The host at its reference speed."""
    return ""


@pytest.fixture(autouse=True)
def frozen_functions(monkeypatch):
    """What the guard wraps is put back after each test."""
    monkeypatch.setattr(live, "run", live.run)
    monkeypatch.setattr(pilot, "attempt", pilot.attempt)
    monkeypatch.setattr(pilot, "ATTEMPTS", pilot.ATTEMPTS)


def test_a_component_that_is_not_up_or_the_battery_is_a_reason_to_wait():
    up = [deployment("keda", "keda-operator"), deployment("pf-hvpa", "prometheus")]
    assert guard.reasons(up, ac=True) == [] and guard.reasons(up, ac=None) == []
    assert guard.reasons(up, ac=False) == ["the host is on battery"]
    assert guard.reasons([*up, deployment("kube-system", "metrics-server", 1, 0)], ac=True) == [
        "kube-system/metrics-server has 0 of 1 pods available"]


def test_the_llm_testbed_must_be_scaled_to_zero():
    assert guard.reasons([deployment("pf-testbed", "llama-mid", 0, 0)], ac=True) == []
    assert guard.reasons([deployment("pf-testbed", "llama-mid", 1, 1)], ac=True) == [
        "pf-testbed/llama-mid is not scaled to zero"]


def test_what_a_run_resets_itself_is_no_reason_to_wait():
    leftovers = [deployment("pf-hvpa", "cpuburn", 8, 3), deployment("pf-hvpa", "planner", 1, 0)]
    assert guard.reasons(leftovers, ac=True) == []


def test_the_check_reads_the_cluster_the_host_and_the_pause_file(tmp_path, monkeypatch):
    monkeypatch.setattr(guard, "PAUSE", tmp_path / "PAUSE")
    monkeypatch.setattr(live, "on_ac_power", lambda: True)
    monkeypatch.setattr(live, "kubectl", lambda *_, **__: json.dumps({"items": [deployment("keda", "keda-operator")]}))
    assert guard.check() == []
    guard.PAUSE.touch()   # the laptop's owner needs it: the present run ends, no other starts
    assert guard.check() == ["paused (PAUSE exists)"]
    guard.PAUSE.unlink()

    def refused(*_, **__):
        raise subprocess.TimeoutExpired("kubectl", 60)

    monkeypatch.setattr(live, "kubectl", refused)
    assert guard.check() == [guard.DOWN]


def test_a_healthy_cluster_starts_a_run_at_once():
    clock = Clock()
    guard.wait_ready(check=lambda: [], revive=lambda: "", settle=False, sleep=clock.sleep, clock=clock)
    assert clock.now == 0.0


def test_after_any_trouble_the_cluster_must_stay_healthy_for_a_while():
    # a restarted cluster first reports the state it had before it stopped
    clock, states = Clock(), iter([["x"], [], ["x"]])
    guard.wait_ready(check=lambda: next(states, []), revive=lambda: "", settle=False, sleep=clock.sleep, clock=clock)
    assert clock.now == 3 * guard.CHECK_S + guard.SETTLE_S


def test_a_cluster_that_is_down_is_started_and_not_every_few_seconds():
    clock, calls = Clock(), []

    def check() -> list[str]:
        return [guard.DOWN] if clock.now < 2.5 * guard.REVIVE_S else []

    guard.wait_ready(check, revive=lambda: calls.append(clock.now) or "started", settle=False,
                     sleep=clock.sleep, clock=clock)
    assert calls == [0.0, guard.REVIVE_S, 2 * guard.REVIVE_S]


def test_only_a_load_that_still_runs_is_deleted_with_its_pod():
    calls = []

    def kubectl(*args: str, **_) -> str:
        calls.append(args)
        return json.dumps({"items": [job("wp17-load-1", {"succeeded": 1}), job("wp17-load-2", {"failed": 1}),
                                     job("wp17-load-3", {"active": 1}), job("wp17-load-4", {}),
                                     job("other", {"active": 1})]})

    assert guard.clear_load(kubectl) == ["wp17-load-3", "wp17-load-4"]
    deleted = [c for c in calls if "delete" in c]
    assert [c[c.index("job") + 1] for c in deleted] == ["wp17-load-3", "wp17-load-4"]
    assert all("--cascade=foreground" in c and "--wait=true" in c for c in deleted)


def test_a_poll_that_fails_does_not_leave_its_load_on_the_next_attempt(tmp_path):
    running, ran = [], []

    def frozen_run(arm, target, regime, calibration, out):
        assert running == [], "loaded twice"
        ran.append(arm)
        running.append(f"wp17-load-{len(ran)}")
        if len(ran) == 1:
            raise RuntimeError("kubectl get pods: TLS handshake timeout")
        running.clear()
        return dict(VALID)

    def clear() -> list[str]:
        gone = list(running)
        running.clear()
        return gone

    live.run = guard.guarded(frozen_run, ready=lambda settle: None, clear=clear, slower=fast)
    rec = pilot.attempt("A4", 2, {}, tmp_path / "cal.json", tmp_path / "A4.json")
    assert rec is not None and rec["attempt"] == 2 and ran == ["A4", "A4"]


def test_an_outage_uses_one_attempt_not_three(tmp_path):
    cluster, calls = {"up": True}, []

    def frozen_run(arm, target, regime, calibration, out):
        calls.append(cluster["up"])
        if len(calls) == 1:
            cluster["up"] = False   # Docker stops during the first attempt
        if not cluster["up"]:
            raise RuntimeError("kubectl: connection refused")
        return dict(VALID)

    live.run = guard.guarded(frozen_run, ready=lambda settle: cluster.update(up=True), clear=lambda: [],
                             slower=fast)
    assert pilot.attempt("A4", 2, {}, tmp_path / "cal.json", tmp_path / "A4.json")["attempt"] == 2
    assert calls == [True, True]


def test_a_load_that_cannot_be_deleted_waits_for_the_cluster_again(tmp_path):
    settles, answers = [], iter([RuntimeError("refused"), []])

    def clear() -> list[str]:
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    run = guard.guarded(lambda *a: "ran", ready=lambda settle: settles.append(settle), clear=clear, slower=fast)
    assert run("A4", 2, {}, tmp_path, tmp_path) == "ran"
    assert settles == [True, True]


def test_a_slow_host_waits_and_is_measured_only_without_an_old_load(tmp_path):
    clock, steps = Clock(), []
    speeds = iter(["the host runs at 60 % of its reference speed"] * 3 + [""])

    def slower() -> str:
        steps.append("speed")
        return next(speeds)

    run = guard.guarded(lambda *a: steps.append("run"), ready=lambda settle: steps.append("ready"),
                        clear=lambda: steps.append("clear") or [], slower=slower, sleep=clock.sleep)
    run("A4", 2, {}, tmp_path, tmp_path)
    assert steps == ["ready", "clear", "speed"] * 4 + ["run"]
    assert clock.now == 3 * guard.SLOW_S


def test_nothing_starts_before_the_host_has_been_compared_with_the_calibrated_one(tmp_path, monkeypatch):
    monkeypatch.setattr(guard.host_speed, "REFERENCE", tmp_path / "host_speed.json")
    monkeypatch.setattr(main_runs, "run_plan", lambda *_: pytest.fail("a run without a speed reference"))
    with pytest.raises(SystemExit, match="host_speed.py"):
        guard.main(["--plan", "main_plan.json", "--out", str(tmp_path / "main")])


def test_only_the_first_run_after_a_start_waits_for_the_cluster_to_settle(tmp_path):
    settles = []
    run = guard.guarded(lambda *a: None, ready=lambda settle: settles.append(settle), clear=lambda: [], slower=fast)
    for _ in range(3):
        run("A4", 2, {}, tmp_path, tmp_path)
    assert settles == [True, False, False]


def test_an_invalid_attempt_survives_a_restart_and_counts_towards_the_three(tmp_path):
    path, tried = tmp_path / "A4.json", []

    def attempt(*args) -> None:
        tried.append(pilot.ATTEMPTS)

    limited = guard.limited(attempt)
    for i in (1, 2):
        (tmp_path / f"A4.attempt{i}.invalid.json").write_text(f'{{"attempt": {i}}}', encoding="utf-8")
    guard.set_aside(tmp_path)
    assert not (tmp_path / "A4.attempt1.invalid.json").exists()   # the next attempt 1 writes this name
    assert len(list(tmp_path.glob("A4.attempt*.invalid.*.json"))) == 2
    limited("A4", 2, {}, tmp_path, path)
    assert tried == [1] and pilot.ATTEMPTS == 3
    (tmp_path / "A4.attempt1.invalid.json").write_text("{}", encoding="utf-8")
    assert limited("A4", 2, {}, tmp_path, path) is None
    assert tried == [1]
    limited("A3", 2, {}, tmp_path, tmp_path / "A3.json")   # another arm's attempts are its own
    assert tried == [1, 3]


def test_kept_attempts_are_never_overwritten(tmp_path):
    for text in ("first", "second"):
        (tmp_path / "A4.attempt1.invalid.json").write_text(text, encoding="utf-8")
        guard.set_aside(tmp_path)
    assert {p.read_text(encoding="utf-8") for p in tmp_path.glob("A4.attempt1.invalid.*.json")} == {"first", "second"}


def test_a_record_cut_off_by_a_power_cut_is_set_aside_and_its_run_repeated(tmp_path):
    whole, cut = tmp_path / "schedule0" / "A3.json", tmp_path / "schedule0" / "A4.json"
    whole.parent.mkdir()
    whole.write_text(json.dumps(VALID), encoding="utf-8")
    cut.write_text(json.dumps(VALID)[:40], encoding="utf-8")
    guard.set_aside(tmp_path)
    assert whole.exists() and not cut.exists()
    (kept,) = cut.parent.glob("A4.unreadable.*.json")
    assert kept.read_text(encoding="utf-8") == json.dumps(VALID)[:40]
    guard.set_aside(tmp_path)   # and stays where it is
    assert kept.exists()


def test_a_second_guard_starts_nothing(tmp_path):
    lock = tmp_path / "guard.lock"
    with guard.single_instance(lock):
        with pytest.raises(SystemExit, match="another"):
            with guard.single_instance(lock):
                raise AssertionError("two guards at once")
    with guard.single_instance(lock):   # the lock goes with its holder
        pass


def test_docker_is_started_before_the_node(monkeypatch):
    calls = []

    def run(cmd, **_):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 1 if cmd[:2] == ["docker", "version"] else 0, "", "")

    monkeypatch.setattr(guard.sys, "platform", "win32")
    assert "Docker Desktop" in guard.revive(run)
    assert calls[-1][0] == "explorer.exe" and not any("start" in c for c in calls)
    monkeypatch.setattr(guard.sys, "platform", "linux")
    assert "by hand" in guard.revive(run)


def test_a_docker_that_hangs_does_not_stop_the_guard(monkeypatch):
    def run(cmd, **kwargs):
        if cmd[0] == "docker":
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(guard.sys, "platform", "win32")
    assert "Docker Desktop" in guard.revive(run)


def test_a_stopped_node_is_started_when_docker_runs():
    calls = []

    def run(cmd, **_):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "29.6.2", "")

    assert guard.NODE in guard.revive(run)
    assert calls[-1] == ["docker", "start", guard.NODE]


def test_the_frozen_driver_gets_whole_paths(tmp_path, monkeypatch):
    # its committed-file check fails on a relative one, as the protocol's command gives
    given = []
    reference(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main_runs, "run_plan", lambda *paths: given.extend(paths) or 0)
    assert guard.main(["--plan", "main_plan.json", "--out", "out/main"]) == 0
    assert given == [tmp_path / "main_plan.json", tmp_path / "out" / "main", main_runs.CALIBRATION]


def test_the_frozen_driver_runs_a_whole_plan_through_the_guard(tmp_path, monkeypatch):
    import run_pilot

    ran, waits, cleared, speeds = [], [], [], []
    reference(tmp_path, monkeypatch)

    def frozen_run(arm, target, regime, calibration, out):
        ran.append((arm, target, regime["seed"]))
        return dict(VALID)

    plan = tmp_path / "main_plan.json"
    plan.write_text(json.dumps({"regimes": [{"width": 2, "sigma": 0.2, "targets": {"A4": 2, "A3": 2, "A1": 0.2},
                                             "schedules": [{"k": 0, "shape": "step_up", "seed": 7,
                                                            "order": ["A1", "A4", "A3"]}]}]}), encoding="utf-8")
    monkeypatch.setattr(run_pilot, "committed_unchanged", lambda path: True)
    monkeypatch.setattr(live, "run", frozen_run)
    monkeypatch.setattr(guard, "wait_ready", lambda **k: waits.append(k["settle"]))
    monkeypatch.setattr(guard, "clear_load", lambda: cleared.append(len(ran)) or [])
    monkeypatch.setattr(guard.host_speed, "slower", lambda: speeds.append(len(ran)) or "")
    args = ["--plan", str(plan), "--out", str(tmp_path / "main")]
    assert guard.main(args) == 0
    assert ran == [("A1", 0.2, 7), ("A4", 2.0, 7), ("A3", 2.0, 7)]
    assert waits == [True, False, False] and cleared == speeds == [0, 1, 2]   # before every run
    assert guard.main(args) == 0 and len(ran) == 3   # a run whose record exists is not repeated
    record = pilot.record_path(tmp_path / "main", 2, 0.2, 0, "A3")
    record.unlink()
    for i in (1, 2, 3):
        record.with_name(f"A3.attempt{i}.invalid.json").write_text("{}", encoding="utf-8")
    assert guard.main(args) == 0 and len(ran) == 3   # nor one with three invalid attempts
    assert not record.with_name("A3.attempt1.invalid.json").exists()   # set aside before the start
    assert live.run is frozen_run                    # and the frozen functions are put back
