"""The runs go on after a stop: only on a testbed that is up, and once."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import resume_cells as rc  # noqa: E402


def deployment(name: str, want: int, have: int) -> dict:
    return {"metadata": {"name": name}, "spec": {"replicas": want}, "status": {"availableReplicas": have}}


def test_every_deployment_but_the_pools_has_to_be_up_and_the_laptop_on_mains():
    up = [deployment("ai-gateway", 1, 1), deployment("postgres", 1, 1), deployment("llama-mid", 2, 0)]
    assert rc.reasons(up, True) == [] and rc.reasons(up, None) == []
    assert rc.reasons(up, False) == ["the laptop is on battery"]
    down = [deployment("ai-gateway", 1, 0), {"metadata": {"name": "tier-lb"}, "spec": {}}, deployment("postgres", 0, 0)]
    assert rc.reasons(down, True) == [f"{n} has 0 of 1 pods available" for n in ("ai-gateway", "tier-lb", "postgres")]


def test_a_cluster_that_does_not_answer_is_down(monkeypatch):
    def fails(*args, **kwargs):
        raise RuntimeError("no route")
    monkeypatch.setattr(rc.main_guard.live, "kubectl", fails)
    assert rc.check() == [rc.main_guard.DOWN]


def test_the_limit_is_lifted_and_the_testbed_waited_for_before_the_runs_go_on(monkeypatch, tmp_path):
    done = []
    monkeypatch.setattr(rc, "LOCK", tmp_path / "resume.lock")
    monkeypatch.setattr(rc.host_clock, "set_limit", lambda mhz: done.append(("limit", mhz)))
    monkeypatch.setattr(rc.main_guard, "wait_ready", lambda check, revive, settle: done.append(("ready", settle)))
    monkeypatch.setattr(rc.subprocess, "call", lambda cmd, cwd: done.append(cmd[-2:]) or 3)
    assert rc.main() == 3
    assert done == [("limit", 0), ("ready", True), [str(HERE / "wp11c.py"), "run"]]


def test_a_second_start_does_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(rc, "LOCK", tmp_path / "resume.lock")
    with rc.main_guard.single_instance(rc.LOCK), pytest.raises(SystemExit, match="nothing started"):
        rc.main()
