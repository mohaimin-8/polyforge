"""WP17's live code fitted to a hosted machine: what changes, what does not, and which schedules run."""

from __future__ import annotations

import json
import sys
from collections import Counter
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
        started_when_due = hosted.cs.job(0.5, 60.0)
        assert container(started_when_due)["command"][:3] == ["python", "-u", "/m/due_arrivals.py"]
        container(started_when_due)["command"][2] = "/m/cpu_curve.py"
        for made, own in ((hosted.live.k6_job("x"), before), (started_when_due, curve)):
            assert container(made)["resources"]["requests"]["cpu"] == "100m"
            container(made)["resources"]["requests"]["cpu"] = container(own)["resources"]["requests"]["cpu"]
            assert made == own and container(own)["resources"]["limits"]["cpu"] == "1"
        assert (hosted.pilot.ATTEMPTS, hosted.cs.LIVE_RESERVE) == (1, pytest.approx(0.35))
    assert hosted.live.k6_job("x") == before and hosted.cs.job(0.5, 60.0) == curve
    assert (hosted.pilot.ATTEMPTS, hosted.cs.LIVE_RESERVE) == (3, 1.25)


def test_the_calibrations_config_map_holds_its_program_too(monkeypatch):
    asked = []
    monkeypatch.setattr(hosted.cs, "kubectl", lambda *args, **kwargs: asked.append(args) or "")
    with hosted.fitted():
        hosted.cs.kubectl("create", "configmap", "wp17-measure", "--from-file=a.py")
        hosted.cs.kubectl("apply", "-f", "-", stdin="x")
    assert asked == [("create", "configmap", "wp17-measure", "--from-file=a.py",
                      f"--from-file={hosted.DUE_ARRIVALS}"), ("apply", "-f", "-")]
    assert hosted.DUE_ARRIVALS.exists()


def test_after_a_rollout_the_network_gets_time_to_forget_the_old_pod(monkeypatch):
    calls = []
    monkeypatch.setattr(hosted.cs, "kubectl", lambda *args, **kwargs: "")
    monkeypatch.setattr(hosted.cs, "set_level", lambda cpu, replicas=1: calls.append((cpu, replicas)))
    monkeypatch.setattr(hosted.live, "reset", lambda: calls.append("reset"))
    monkeypatch.setattr(hosted.time, "sleep", calls.append)
    with hosted.fitted():
        hosted.cs.set_level(0.25, 2)
        hosted.live.reset()
    assert calls == [(0.25, 2), hosted.SETTLE_S, "reset", hosted.SETTLE_S]
    hosted.live.reset()
    assert calls[-1] == "reset"


def test_a_level_of_the_calibration_starts_from_an_empty_service(monkeypatch):
    """Four cores do not hold the old pod beside the new ones, and a rollout waits until they do."""
    calls = []
    monkeypatch.setattr(hosted.cs, "kubectl", lambda *args, **kwargs: calls.append(args[:2]) or "")
    monkeypatch.setattr(hosted.cs, "set_level", lambda cpu, replicas=1: calls.append((cpu, replicas)))
    monkeypatch.setattr(hosted.time, "sleep", lambda seconds: None)
    with hosted.fitted():
        hosted.cs.set_level(1.0, 3)
    assert calls == [("scale", "deployment/cpuburn"), ("wait", "--for=delete"), (1.0, 3)]


def test_the_calibration_begins_with_the_horizontal_points(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(hosted.cs, "main", lambda argv: seen.append((hosted.cs.LEVELS, argv)) or 0)
    levels = hosted.cs.LEVELS
    assert hosted.calibrate(tmp_path) == 0
    assert seen == [((), ["--out", str(tmp_path)]), (levels, ["--out", str(tmp_path)])]


def test_the_horizontal_points_fit_three_cores_and_the_lattice():
    assert all(r <= hosted.cs.RMAX and r * c <= 3.0 for r, c in hosted.POINTS)
    with hosted.fitted():
        assert hosted.cs.replica_points(3.35) == list(hosted.POINTS)


def test_inside_the_block_the_live_code_knows_four_arms(tmp_path):
    plan = hosted.pilot_plan(PREDICTIONS)
    orders = [tuple(sc["order"]) for sc in plan["regimes"][0]["schedules"]]
    with pytest.raises(ValueError, match="once each"):
        hosted.pilot.run_schedule(tmp_path, 2, 0.2, 0, {}, {}, tmp_path, report_only=True, arms=orders[0])
    with hosted.fitted():
        for arms in orders:
            assert hosted.pilot.run_schedule(tmp_path, 2, 0.2, 0, {}, {}, tmp_path, report_only=True, arms=arms) == {}
        assert set(hosted.smoke_live.pilot_targets(PREDICTIONS)) == {"A1", "A2", "A3", "A4"}
    assert hosted.pilot.ARMS == ("A4", "A3", "A1") and len(hosted.pilot.ORDERS) == 6


def decision(before: int, after: int, *statuses: int) -> dict:
    acts = [["scale", after, 200], *(["resize", f"pod{i}", status] for i, status in enumerate(statuses))]
    return {"replicas": before, "next": [after, 0.5], "acts": acts, "rate_rps": 10.0}


def test_a_resize_may_miss_only_the_pods_its_own_decision_scaled_away():
    fine = [decision(5, 3, 200, 404, 200, 200, 404)] * 6
    one_more = [*fine, decision(5, 4, 404, 404)]
    growing, refused = [*fine, decision(3, 5, 404)], [*fine, decision(5, 3, 422)]
    with hosted.fitted():
        assert hosted.smoke_live.planner_checks(fine, 10.0) == []
        for wrong in (one_more, growing, refused):
            assert "1 planner acts not answered 2xx" in hosted.smoke_live.planner_checks(wrong, 10.0)[0]
    assert "404" in hosted.smoke_live.planner_checks(fine, 10.0)[0]


def objects(rate: str | None, advised: bool) -> dict:
    metric = [{"external": {"current": {"averageValue": rate}}}] if rate else None
    advice = {"recommendation": {"containerRecommendations": [{"target": {"cpu": "250m"}}]}} if advised else {}
    return {"hpa": [{"currentMetrics": metric}], "vpa": [advice]}


def test_a2_worked_when_its_hpa_read_a_rate_and_its_vpa_gave_advice():
    assert hosted.rate_checks(objects("5075m", True)) == []
    assert ["request rate" in p for p in hosted.rate_checks(objects("0", True))] == [True]
    assert ["request rate" in p for p in hosted.rate_checks(objects(None, True))] == [True]
    assert ["recommendation" in p for p in hosted.rate_checks(objects("5", False))] == [True]


def test_the_smoke_run_of_a2_keeps_what_its_autoscalers_read(monkeypatch, tmp_path):
    monkeypatch.setattr(hosted.smoke_live, "OUT", tmp_path)
    monkeypatch.setattr(hosted.smoke_live, "run_arm", lambda arm, *rest: {"arm": arm, "problems": []})
    monkeypatch.setattr(hosted.smoke_live, "a1_objects", lambda: objects("0", True))
    assert hosted.smoke_arm("A1", 0.2, {}, 10.0) == {"arm": "A1", "problems": []}
    rec = hosted.smoke_arm("A2", 5.0, {}, 10.0)
    assert len(rec["problems"]) == 1 and json.loads((tmp_path / "A2.json").read_text(encoding="utf-8")) == rec


def test_the_pilot_visits_every_regime_twice_with_four_arms():
    plan = hosted.pilot_plan(PREDICTIONS)
    assert {(r["width"], r["sigma"]) for r in plan["regimes"]} == {(w, s) for w in (1, 2, 4) for s in (0.05, 0.2, 0.4)}
    schedules = [sc for r in plan["regimes"] for sc in r["schedules"]]
    assert sorted(sc["k"] for sc in schedules) == list(range(18)) and len(hosted.numbered(plan)) == 18
    assert all(sc["seed"] == sc["k"] and tuple(sc["order"]) == hosted.four_arms.order(sc["k"]) for sc in schedules)
    assert set(Counter(json.dumps(sc["shape"]) for sc in schedules).values()) == {3}
    for r in plan["regimes"]:
        assert set(r["targets"]) == set(hosted.four_arms.ARMS) and len(r["schedules"]) == hosted.PILOT_COPIES


def test_a_schedule_runs_its_arms_in_the_plans_order_and_names_what_is_missing(monkeypatch, tmp_path):
    plan, calls = hosted.pilot_plan(PREDICTIONS), []

    def run_schedule(out, width, sigma, k, targets, demand, calibration, arms) -> dict:
        calls.append((width, sigma, k, arms, demand["shape"], demand["seed"], len(demand["rates"])))
        return {arm: 1.0 for arm in arms if arm != "A1"}

    monkeypatch.setattr(hosted.pilot, "run_schedule", run_schedule)
    regime, sc = hosted.numbered(plan)[8]
    assert hosted.run_schedule(plan, 8, RESEARCH / "calibration.json", tmp_path) == ["A1"]
    assert calls == [(regime["width"], regime["sigma"], sc["k"], hosted.four_arms.order(sc["k"]), sc["shape"],
                      sc["k"], 360)]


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
    regime, sc = hosted.numbered(hosted.pilot_plan(PREDICTIONS))[0]
    place = hosted.pilot.record_path(out, regime["width"], regime["sigma"], sc["k"], "A4").parent
    kept = json.loads((place / "machine.json").read_text(encoding="utf-8"))
    assert kept["node"]["node_cpu"] == 2.0 and kept["sha256_mb_s"] == FAST["sha256_mb_s"]


def test_the_numbers_are_one_per_schedule(tmp_path, capsys):
    plan = tmp_path / "plan.json"
    assert hosted.main(["pilot-plan", "--predictions", str(RESEARCH / "predictions.json"), "--out", str(plan)]) == 0
    assert hosted.main(["numbers", "--plan", str(plan)]) == 0
    assert json.loads(capsys.readouterr().out) == list(range(18))
