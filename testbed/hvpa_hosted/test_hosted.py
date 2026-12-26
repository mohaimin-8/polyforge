"""WP17's live code fitted to a hosted machine: what changes, what does not, and which schedules run."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import hosted  # noqa: E402

RESEARCH = hosted.REPO / "research" / "hvpa"
PREDICTIONS = json.loads((RESEARCH / "predictions.json").read_text(encoding="utf-8"))
FAST = {"sha256_mb_s": {"alone": 2058.0, "each_of_3": 2040.0}}


def container(job: dict) -> dict:
    return job["spec"]["template"]["spec"]["containers"][0]


def test_inside_the_block_a_generator_asks_for_a_tenth_of_a_core_and_nothing_else_changes():
    before, curve = hosted.live.k6_job("x"), hosted.cs.job(0.5, 60.0)
    with hosted.fitted():
        for made, own in ((hosted.live.k6_job("x"), before), (hosted.cs.job(0.5, 60.0), curve)):
            assert container(made)["resources"]["requests"]["cpu"] == "100m"
            container(made)["resources"]["requests"]["cpu"] = container(own)["resources"]["requests"]["cpu"]
            assert made == own and container(own)["resources"]["limits"]["cpu"] == "1"
        assert (hosted.pilot.ATTEMPTS, hosted.cs.LIVE_RESERVE) == (1, pytest.approx(0.35))
    assert hosted.live.k6_job("x") == before and hosted.cs.job(0.5, 60.0) == curve
    assert (hosted.pilot.ATTEMPTS, hosted.cs.LIVE_RESERVE) == (3, 1.25)


def test_after_a_rollout_the_network_gets_time_to_forget_the_old_pod(monkeypatch):
    calls = []
    monkeypatch.setattr(hosted.cs, "set_level", lambda cpu, replicas=1: calls.append((cpu, replicas)))
    monkeypatch.setattr(hosted.live, "reset", lambda: calls.append("reset"))
    monkeypatch.setattr(hosted.time, "sleep", calls.append)
    with hosted.fitted():
        hosted.cs.set_level(0.25, 2)
        hosted.live.reset()
    assert calls == [(0.25, 2), hosted.SETTLE_S, "reset", hosted.SETTLE_S]
    hosted.live.reset()
    assert calls[-1] == "reset"


def test_the_horizontal_points_fit_three_cores_and_the_lattice():
    assert all(r <= hosted.cs.RMAX and r * c <= 3.0 for r, c in hosted.POINTS)
    with hosted.fitted():
        assert hosted.cs.replica_points(3.35) == list(hosted.POINTS)


def test_the_pilots_plan_is_pilot_py():
    plan = hosted.pilot_plan(PREDICTIONS)
    assert [(r["width"], r["sigma"]) for r in plan["regimes"]] == [(2, 0.2), (4, 0.2), (4, 0.05)]
    for r in plan["regimes"]:
        assert set(r["targets"]) == set(hosted.pilot.ARMS)
        assert [sc["seed"] for sc in r["schedules"]] == [sc["k"] for sc in r["schedules"]] == list(range(6))
        assert [tuple(sc["order"]) for sc in r["schedules"]] == [hosted.pilot.order(k) for k in range(6)]
    assert len(hosted.numbered(plan)) == 18


def test_a_schedule_runs_its_arms_in_the_plans_order_and_names_what_is_missing(monkeypatch, tmp_path):
    plan, calls = hosted.pilot_plan(PREDICTIONS), []

    def run_schedule(out, width, sigma, k, targets, demand, calibration, arms) -> dict:
        calls.append((width, sigma, k, arms, demand["shape"], demand["seed"], len(demand["rates"])))
        return {arm: 1.0 for arm in arms if arm != "A1"}

    monkeypatch.setattr(hosted.pilot, "run_schedule", run_schedule)
    assert hosted.run_schedule(plan, 8, RESEARCH / "calibration.json", tmp_path) == ["A1"]
    assert calls == [(4, 0.2, 2, hosted.pilot.order(2), "ramp", 2, 360)]


@pytest.fixture
def calibration(tmp_path) -> Path:
    (tmp_path / hosted.CALIBRATION).write_text(json.dumps({"node_cpu": 3.35}), encoding="utf-8")
    (tmp_path / hosted.MACHINE).write_text(json.dumps(FAST), encoding="utf-8")
    return tmp_path


def test_a_slower_machine_or_another_share_of_the_node_is_refused(calibration):
    slow = {"sha256_mb_s": {"alone": 2058.0, "each_of_3": 1800.0}}
    assert hosted.refusal(FAST, {"node_cpu": 3.35}, calibration) is None
    assert "hashes" in hosted.refusal(slow, {"node_cpu": 3.35}, calibration)
    assert "3.15 cores" in hosted.refusal(FAST, {"node_cpu": 3.15}, calibration)


def test_the_node_leaves_what_nobody_else_asks_for():
    node = {"items": [{"status": {"allocatable": {"cpu": "4"}}}]}
    pods = [{"metadata": {"namespace": "kube-system", "name": "x"}, "spec": {"containers": [
        {"resources": {"requests": {"cpu": "300m"}}}]}},
        {"metadata": {"namespace": "pf-hvpa", "name": "y", "labels": {"app.kubernetes.io/name": "cpuburn"}},
         "spec": {"containers": [{"resources": {"requests": {"cpu": "2"}}}]}}]
    with hosted.fitted():
        free = hosted.node_free(lambda *args: json.dumps(node if "nodes" in args else {"items": pods}))
    assert free["node_cpu"] == pytest.approx(3.35)


def test_a_schedule_on_a_refused_machine_keeps_the_facts_and_runs_nothing(monkeypatch, calibration, tmp_path):
    plan, facts, out = tmp_path / "plan.json", tmp_path / "now.json", tmp_path / "runs"
    plan.write_text(json.dumps(hosted.pilot_plan(PREDICTIONS)), encoding="utf-8")
    facts.write_text(json.dumps(FAST), encoding="utf-8")
    monkeypatch.setattr(hosted, "node_free", lambda: {"node_cpu": 2.0})
    monkeypatch.setattr(hosted.pilot, "run_schedule", lambda *a, **k: pytest.fail("a run on a refused machine"))
    args = ["schedule", "--plan", str(plan), "--number", "0", "--calibration", str(calibration), "--machine",
            str(facts), "--out", str(out)]
    assert hosted.main(args) == 1
    kept = json.loads((out / "w2_s0.2" / "schedule0" / "machine.json").read_text(encoding="utf-8"))
    assert kept["node"]["node_cpu"] == 2.0 and kept["sha256_mb_s"] == FAST["sha256_mb_s"]


def test_the_numbers_are_one_per_schedule(tmp_path, capsys):
    plan = tmp_path / "plan.json"
    assert hosted.main(["pilot-plan", "--predictions", str(RESEARCH / "predictions.json"), "--out", str(plan)]) == 0
    assert hosted.main(["numbers", "--plan", str(plan)]) == 0
    assert json.loads(capsys.readouterr().out) == list(range(18))
