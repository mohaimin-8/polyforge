"""A live run against a cluster that is only pretended: what is asked of it, in which order, and what is kept."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import h11_run as hr  # noqa: E402
import seven_arms as sa  # noqa: E402

CALIBRATION = HERE.parent / "hvpa_hosted" / "calibration" / "calibration.json"
PLANT = sa.queue_twin.service_plant.from_calibration(CALIBRATION)
SETTING = {**dict.fromkeys(sa.PLANNERS, (1.0,)), **dict.fromkeys(("keda", "keda_vpa"), (1.0, 0.7, 0.0)),
           "fixed": (2, 1.0)}
RATES = [6.0] * 30


def pod(name: str, cores: float = 0.5, phase: str = "Running", ready: bool = True, label: str = "cpuburn",
        gone: bool = False, held: float | None = None, restarts: int = 0) -> dict:
    status = {"phase": phase, "conditions": [{"type": "Ready", "status": str(ready)},
                                             {"type": "PodScheduled", "status": str(phase == "Running")}],
              "containerStatuses": [{"name": label, "restartCount": restarts,
                                     **({"resources": {"requests": {"cpu": f"{held * 1000:.0f}m"}}} if held else {})}]}
    return {"metadata": {"name": name, "labels": {"app.kubernetes.io/name": label},
                         **({"deletionTimestamp": "now"} if gone else {})},
            "spec": {"containers": [{"name": label, "resources": {"requests": {"cpu": f"{cores * 1000:.0f}m"}}}]},
            "status": status}


class FakeCluster:
    """The API as far as a run asks it, on a clock of its own."""

    def __init__(self, rates: list[float], started_after: float = 4.0) -> None:
        self.now, self.rates, self.after = 1000.0, rates, started_after
        self.replicas, self.cores, self.asked, self.applied = 2, 0.5, [], []
        self.job, self.job_at, self.ending = None, None, 0
        self.decisions, self.refuse = True, None
        self.last_load_seen_until = 0.0      # Prometheus' rate looks 30 s back, into the last arm's run

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    @property
    def began(self) -> float | None:
        return None if self.job_at is None else self.job_at + self.after

    def ended(self) -> bool:
        return self.job_at is not None and self.now >= self.began + 10.0 * len(self.rates) + 1.0

    def pods(self) -> list[dict]:
        service = [pod(f"cpuburn-{i}", self.cores) for i in range(self.replicas)]
        planner = [pod("planner-0", 0.25, label="planner")] if "Deployment" in self.kinds() else []
        k6 = [] if self.job is None else [{"metadata": {"name": "k6", "labels": {"job-name": self.job}}, "spec": {},
                                           "status": {"phase": "Succeeded" if self.ended() else "Running"}}]
        return [*service, *planner, *k6]

    def kinds(self) -> list[str]:
        return [o["kind"] for _, o in self.applied]

    def summary(self) -> str:
        n = round(sum(self.rates) * 10)
        minutes = {f"on_time{{minute:{m}}}": {"values": {"passes": n // 5 - 2, "fails": 2}} for m in range(5)}
        metrics = {"iterations": {"values": {"count": n - 3}}, "dropped_iterations": {"values": {"count": 3}},
                   "on_time": {"values": {"passes": n - 10, "fails": 7}}, "latency": {"values": {"med": 50.0}},
                   "began_ms": {"values": {"value": self.began * 1000}}, **minutes}
        return f"noise\n{hr.BEGIN}\n{json.dumps(metrics)}\n{hr.END}\n"

    def planner_log(self) -> str:
        n = int((10 * len(self.rates) - 40) // 30) + 1 if self.decisions else 0
        lines = [{"event": "decision", "t": self.began + 38 + 30 * i, "next": [2, 0.5], "acts": []} for i in range(n)]
        return "\n".join(["starting", *map(json.dumps, lines)])

    def kubectl(self, *args: str, stdin: str | None = None, check: bool = True, timeout: float = 900) -> str:
        self.asked.append((self.now, args))
        words = [a for a in args if a not in ("-n", hr.NAMESPACE, "kube-system")]
        if self.refuse and self.refuse in words:
            raise RuntimeError(f"no answer to {words[:2]}")
        if words[0] == "apply":
            for o in json.loads(stdin)["items"]:
                self.applied.append((self.now, o))
                if o["kind"] == "Job":
                    self.job, self.job_at = o["metadata"]["name"], self.now
        elif words[0] == "delete" and words[1:3] == ["deployment", "planner"]:
            self.applied = [a for a in self.applied if a[1]["kind"] != "Deployment"]
        elif words[0] == "scale":
            self.replicas = int(words[-1].split("=")[1])
        elif words[0] == "patch":
            spec = json.loads(words[-1])["spec"]
            self.replicas = spec["replicas"]
            asked = spec["template"]["spec"]["containers"][0]["resources"]["requests"]["cpu"]
            self.cores = int(asked[:-1]) / 1000
        elif words[:2] == ["get", "pods"]:
            return json.dumps({"items": self.pods()})
        elif words[:2] == ["get", "--raw"]:
            now_seen = self.began is not None and self.now >= self.began + 3
            rate = 6.0 if now_seen or self.now < self.last_load_seen_until else 0.0
            at = self.began or 0.0
            return json.dumps({"data": {"result": [{"value": [self.now, str(rate)],
                                                    "values": [[at, "1"], [at + 10, "2"]]}]}})
        elif words[0] == "get":
            status = {"currentMetrics": [{"external": {"current": {"averageValue": "3500m"}}}],
                      "recommendation": {"containerRecommendations": [{"target": {"cpu": "250m"}}]}}
            return json.dumps({"items": [{"kind": words[1], "status": status}]})
        elif words[0] == "logs":
            return self.summary() if words[1].startswith("job/") else self.planner_log()
        return ""


@pytest.fixture
def cluster(monkeypatch) -> FakeCluster:
    fake = FakeCluster(RATES)
    monkeypatch.setattr(hr, "kubectl", fake.kubectl)
    monkeypatch.setattr(hr, "time", fake)
    return fake


def one_run(arm: str) -> dict:
    return hr.run(arm, SETTING[arm], {"rates": RATES, "shape": "step_up", "sigma": 0.2, "seed": 1}, PLANT, CALIBRATION)


@pytest.mark.parametrize("arm", sa.ARMS)
def test_a_whole_run_is_a_measurement(cluster, arm):
    rec = one_run(arm)
    assert rec["problems"] == [] and (rec["arm"], rec["setting"]) == (arm, list(SETTING[arm]))
    pods, cores = sa.first(arm, SETTING[arm])
    assert rec["cost"] == pytest.approx(pods * cores * 300 / 3600 * PLANT.price_core_hr)
    assert (rec["requests"], rec["late"]) == (1800, 10) and rec["J"] == pytest.approx(rec["cost"] + 10 * sa.KAPPA)
    assert json.loads(json.dumps(rec)) == rec


@pytest.mark.parametrize("arm", sa.ARMS)
def test_nothing_of_the_last_run_is_left_when_the_first_pods_come(cluster, arm):
    cluster.replicas = 5
    one_run(arm)
    words = [" ".join(a for a in args if a not in ("-n", hr.NAMESPACE, "kube-system")) for _, args in cluster.asked]
    patched = next(i for i, w in enumerate(words) if w.startswith("patch"))
    for before in ("delete scaledobject", "delete hpa", "delete verticalpodautoscaler", "delete deployment planner",
                   "scale deployment cpuburn --replicas=0", "delete pods",
                   f"rollout restart deployment/{hr.RECOMMENDER}"):
        assert any(w.startswith(before) for w in words[:patched]), before


@pytest.mark.parametrize("arm", [a for a in sa.ARMS if a != "fixed"])
def test_no_controller_sees_the_last_arms_requests(cluster, arm):
    """In the pilot they were still in the rate's window: from the second arm on a planner decided 15 s after the
    load's start, on half of its rate."""
    cluster.last_load_seen_until = cluster.now + 50.0
    rec = one_run(arm)
    at = {o["kind"]: t for t, o in cluster.applied}
    assert at["Deployment"] >= cluster.last_load_seen_until and rec["problems"] == []


@pytest.mark.parametrize("arm", ["keda", "keda_vpa"])
def test_the_autoscalers_come_30_s_after_the_load_was_seen_and_the_idle_pod_before_it(cluster, arm):
    rec = one_run(arm)
    at = {o["kind"]: t for t, o in cluster.applied}
    assert at["Deployment"] < at["Job"] < cluster.began and 33 <= at["ScaledObject"] - cluster.began <= 45
    assert rec["controllers_s"] == pytest.approx(at["ScaledObject"] - cluster.began, abs=1.0)
    assert ("VerticalPodAutoscaler" in at) is (arm == "keda_vpa")


def test_a_planner_is_there_before_the_load_with_all_that_it_imports(cluster):
    one_run("joint")
    at = {(o["kind"], o["metadata"]["name"]): t for t, o in cluster.applied}
    assert at["Deployment", "planner"] < at["Job", cluster.job]
    files = next(o["data"] for _, o in cluster.applied if o["metadata"]["name"] == hr.PLANNER_CODE)
    assert set(files) == {"lattice.py", "service_plant.py", "planner_pod.py", "outlook.py", "planner_h11.py",
                          "calibration.json"}
    pod = next(o for _, o in cluster.applied if o["kind"] == "Deployment")["spec"]["template"]["spec"]
    assert all(isinstance(word, str) for word in pod["containers"][0]["command"])
    load = next(o["data"] for _, o in cluster.applied if o["metadata"]["name"] == hr.LOAD_CODE)
    assert json.loads(load["schedule.json"]) == {"step_s": 10.0, "rates": RATES, "slo_s": PLANT.slo_s, "max_vus": 400}


def test_the_first_allocation_must_stand_before_the_load(cluster, monkeypatch):
    monkeypatch.setattr(cluster, "pods", lambda: [pod("a", 0.5), pod("b", 0.5, ready=False)])
    with pytest.raises(RuntimeError, match="first allocation"):
        hr.begin(2, 0.5)


def test_pods_that_are_dead_or_going_do_not_count():
    items = [pod("a", 1.0), pod("b", 1.0, ready=False), pod("c", 1.0, "Pending", False), pod("d", 1.0, "Failed", False),
             pod("e", 1.0, gone=True), pod("planner-1", 0.25, label="planner")]
    assert hr.reading(7.0, items) == {"t": 7.0, "pods": 3, "ready": 1, "cores": 2.0, "dead": 1}


def test_a_pod_costs_what_it_holds_not_what_was_asked_for():
    assert hr.reading(0.0, [pod("a", 2.0, held=0.5)])["cores"] == 0.5
    assert hr.reading(0.0, [pod("a", 2.0)])["cores"] == 2.0


def test_the_cost_is_counted_from_the_loads_start_to_its_end():
    polls = [{"t": t, "cores": c} for t, c in ((90.0, 1.0), (105.0, 2.0), (110.0, 4.0), (125.0, 8.0))]
    assert hr.core_seconds(polls, 100.0, 120.0) == pytest.approx(5 * 1.0 + 5 * 2.0 + 10 * 4.0)


def spoiled(rec: dict, **changes) -> list[str]:
    return hr.problems({**rec, **changes})


def test_what_speaks_against_a_run(cluster):
    rec = one_run("joint")
    planner = rec["planner"]
    assert "k6" in spoiled(rec, k6_job="Failed")[0] and "gap" in spoiled(rec, max_gap_s=40.0)[0]
    assert "requests" in spoiled(rec, requests=rec["planned"] * 1.03)[0]
    assert "decisions" in spoiled(rec, planner={**planner, "decisions": planner["decisions"][:3]})[0]
    assert "errors" in spoiled(rec, planner={**planner, "errors": 9})[0]
    assert "restarted" in spoiled(rec, helper_restarts=1)[0]
    assert "summary" in spoiled(rec, load=None, k6_error="ValueError")[0]
    early = [{**planner["decisions"][0], "t": 15.5}, *planner["decisions"]]
    assert "window" in spoiled(rec, planner={**planner, "decisions": early})[0]


def test_what_speaks_against_an_autoscalers_run(cluster):
    rec = one_run("keda_vpa")
    assert "KEDA" in spoiled(rec, autoscalers={**rec["autoscalers"], "hpa": [{}]})[0]
    assert "VPA" in spoiled(rec, autoscalers={**rec["autoscalers"], "vpa": [{}]})[0]
    assert "started" in spoiled(rec, controllers_s=None)[0] and "started" in spoiled(rec, controllers_s=200.0)[0]
    assert "window" in spoiled(rec, controllers_s=12.0)[0]


def test_a_run_that_fails_on_the_way_says_so_and_ends_its_load(cluster):
    cluster.refuse = "logs"
    rec = one_run("fixed")
    assert rec["problems"] == ["RuntimeError: no answer to ['logs', 'job/" + cluster.job + "']"]
    assert any(args[2:4] == ("delete", "job") for _, args in cluster.asked)


def test_the_share_of_time_that_another_machine_took():
    assert hr.stolen((10, 0, 10, 70, 0, 0, 0, 0), (20, 0, 20, 140, 0, 0, 0, 10)) == pytest.approx(0.1)
    assert hr.stolen(None, None) is None
