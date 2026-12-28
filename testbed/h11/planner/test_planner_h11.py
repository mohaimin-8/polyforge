"""H11's planner pod against a made-up Kubernetes API and a made-up Prometheus."""

from __future__ import annotations

import io
import json
import sys
import urllib.parse
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
for p in (HERE, REPO / "testbed" / "hvpa" / "planner", REPO / "research" / "hvpa"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import outlook  # noqa: E402
import planner_h11 as ph  # noqa: E402
from service_plant import from_calibration  # noqa: E402

PLANT = from_calibration(REPO / "testbed" / "hvpa_hosted" / "calibration" / "calibration.json")


def pod(name: str, cpu: float, phase: str = "Running", ready: bool = True) -> dict:
    return {"metadata": {"name": name},
            "spec": {"containers": [{"name": "cpuburn", "resources": {"requests": {"cpu": f"{int(cpu * 1000)}m"}}}]},
            "status": {"phase": phase, "conditions": [{"type": "Ready", "status": str(ready)}]}}


class FakeKube:
    """Pods that appear not ready, at the template's half core."""

    def __init__(self, *pods: dict) -> None:
        self.have, self.calls = {p["metadata"]["name"]: p for p in pods}, []

    def replicas(self) -> int:
        return len(self.have)

    def pods(self) -> list[dict]:
        return list(self.have.values())

    def scale(self, n: int) -> int:
        self.calls.append(("scale", n))
        names = list(self.have)
        self.have = {k: self.have[k] for k in names[:n]}
        self.have.update({f"new{i}": pod(f"new{i}", 0.5, "Pending", False) for i in range(len(names), n)})
        return 200

    def resize(self, name: str, cores: float) -> int:
        self.calls.append(("resize", name, cores))
        self.have[name] = pod(name, cores)
        return 200


def planner(kube, rate=10.0, waiting=0.0, way="joint", remembers=True, headroom=1.0, choice=None):
    logs, settings = [], ph.Settings(way, remembers, 2, headroom, 1e-5)
    made = ph.Planner(kube, PLANT, settings, lambda: rate, lambda: waiting, logs.append)
    if choice:
        made.choose = lambda seen: (choice, {})
    return made, logs


def test_it_decides_with_the_twins_function_on_what_it_read():
    kube = FakeKube(pod("a", 0.5), pod("b", 0.5, "Pending", False))
    made, logs = planner(kube, rate=20.0, waiting=33.0, headroom=1.5)
    rec = made.decide_and_act(0.0)
    seen = outlook.Seen(30.0, 33.0, 1, 2, 0.5)
    chosen, info = outlook.decide(PLANT, seen, 2, "joint", True, 1e-5)
    assert rec["next"] == chosen and rec["joint"] == info["joint"] and logs == [rec]
    assert {k: rec[k] for k in ("rate", "waiting", "ready", "replicas", "cpu")} == seen._asdict()
    assert len(kube.have) == chosen[0] and {ph.pod_cpu(p) for p in kube.pods()} == {chosen[1]}


def test_cpu_is_freed_before_it_is_taken():
    kube = FakeKube(*(pod(n, 1.0) for n in "ab"))
    planner(kube, choice=(4, 0.5))[0].decide_and_act(0.0)
    assert kube.calls == [("resize", "a", 0.5), ("resize", "b", 0.5), ("scale", 4)]
    kube = FakeKube(*(pod(n, 0.5) for n in "abcd"))
    planner(kube, choice=(2, 1.0))[0].decide_and_act(0.0)
    assert kube.calls == [("scale", 2), ("resize", "a", 1.0), ("resize", "b", 1.0)]


def test_the_state_it_plans_from_is_the_cpu_it_asked_for():
    kube = FakeKube(pod("a", 0.5), pod("b", 0.5))
    made, logs = planner(kube, choice=(2, 1.0))
    made.decide_and_act(0.0)
    kube.have = {n: pod(n, 0.5) for n in "ab"}            # the node has not granted it yet
    made.decide_and_act(30.0)
    assert logs[1]["cpu"] == 1.0


def test_pods_that_the_node_refused_are_not_pods():
    body = {"items": [pod("a", 0.5), pod("dead", 0.5, "Failed", False), pod("b", 0.5, "Pending", False)]}
    kube = ph.Cluster("ns", "token", None, opener=lambda req, timeout, context: Answer(body))
    assert [(p["metadata"]["name"], ph.serves(p)) for p in kube.pods()] == [("a", True), ("b", False)]


class Answer(io.BytesIO):
    status = 200

    def __init__(self, body: dict) -> None:
        super().__init__(json.dumps(body).encode())


@pytest.mark.parametrize("result, value", [([{"value": [0, "7.5"]}], 7.5), ([], 0.0)])
def test_prometheus_is_asked_and_silence_is_nothing(result, value):
    asked = []

    def opener(url, timeout):
        asked.append(urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["query"][0])
        return Answer({"data": {"result": result}})

    assert ph.asked("http://prometheus:9090", ph.WAITING_QUERY, opener) == value
    assert asked == ["sum(cpuburn_in_flight)"]


def test_the_first_decision_comes_a_window_after_the_load_and_then_every_30_s():
    clock, rates = [100.0], iter([0.0, 0.0, 5.0, *[5.0] * 50])

    class Stop(Exception):
        pass

    def sleep(seconds: float) -> None:
        clock[0] += seconds
        if clock[0] > 215.0:
            raise Stop

    kube = FakeKube(pod("a", 0.5), pod("b", 0.5))
    made, logs = planner(kube, choice=(2, 0.5))
    made.rate = lambda: next(rates)
    with pytest.raises(Stop):
        ph.loop(made, lambda: clock[0], sleep)
    assert [r["t"] for r in logs if r["event"] == "decision"] == [140.0, 170.0, 200.0]


def test_a_reading_that_fails_is_logged_and_the_next_decision_is_made():
    clock, logs = [0.0], []
    answers = iter([5.0, OSError("no answer"), 5.0, 5.0, 5.0])

    def rate() -> float:
        got = next(answers)
        if isinstance(got, Exception):
            raise got
        return got

    def sleep(seconds: float) -> None:
        clock[0] += seconds
        if clock[0] > 65.0:
            raise KeyboardInterrupt

    kube = FakeKube(pod("a", 0.5), pod("b", 0.5))
    made = ph.Planner(kube, PLANT, ph.Settings("apart", False, 1, 1.0, 1e-5), rate, lambda: 0.0, logs.append)
    with pytest.raises(KeyboardInterrupt):
        ph.loop(made, lambda: clock[0], sleep)
    assert [(r["event"], r["t"]) for r in logs if r["event"] != "reconcile"] == [("error", 30.0), ("decision", 60.0)]
    assert "no answer" in logs[0]["error"]


def test_its_command_line_names_every_setting():
    args = ph.arguments(["--way", "order", "--model", "remembers", "--width", "4", "--headroom", "1.75",
                         "--kappa", "1e-5", "--calibration", "/m/calibration.json"])
    assert ph.settings(args) == ph.Settings("order", True, 4, 1.75, 1e-5)
