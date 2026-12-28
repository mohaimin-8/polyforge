"""One live run of H11: one arm, one demand (programme 2).

  clear     the last arm's objects, its planner and every pod of the service are gone before anything new comes. In the
            pilot of 27 December the old planner lived on for up to 30 s and moved the next arm's service. The VPA's
            recommender starts anew, so it knows nothing of the last run, and nothing else comes before the last
            load has left the window of the rate. In H11's pilot it had not: from the second arm on a planner
            decided 15 s after the load's start, and saw half of its rate;
  begin     the arm's first allocation, every pod of it ready, and SETTLE_S for the cluster's network;
  load      k6 in the cluster sends the demand's rate step by step (load.js);
  control   a planner's pod is there before the load and decides for the first time 30 s after it has seen it. KEDA and
            the VPA are applied at that same moment: before, a rate over the last 30 s would be too low;
  watch     every POLL_S the service's pods: how many live, how many serve, and the cores that they hold;
  keep      k6's summary, the planner's decisions, the autoscalers' status, Prometheus' series, and whatever speaks
            against the run as a measurement (`problems`). That never looks at how well the arm did.

J is the cost of the cores between the load's start and its end, plus KAPPA for each late request: an answer after the
SLO, an error, or a request that k6 could not send.
"""

from __future__ import annotations

import json
import math
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for p in (HERE, HERE / "planner", HERE.parent / "hvpa_hosted", HERE.parent / "hvpa", HERE.parent / "hvpa" / "planner"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import hosted  # noqa: E402
import live  # noqa: E402
import queue_twin  # noqa: E402
import seven_arms  # noqa: E402
from live import NAMESPACE, RECOMMENDER, cpu_cores, kubectl  # noqa: E402
from planner_h11 import RATE_QUERY, RATE_WINDOW_S, WAITING_QUERY  # noqa: E402

POLL_S, SETTLE_S, GONE_S = 5.0, 15.0, 240.0
OVERTIME_S = 180.0                   # for k6 to begin, and to wait for its last requests
SERIES_S = 10
NAME = "app.kubernetes.io/name"
SERVICE = "cpuburn"
PLANNER_CODE, LOAD_CODE = "wp17-planner", "wp17-load"        # the ConfigMaps that H8's pods mount
CODE = (REPO / "research" / "hvpa" / "lattice.py", REPO / "research" / "hvpa" / "service_plant.py",
        HERE.parent / "hvpa" / "planner" / "planner_pod.py", HERE / "planner" / "outlook.py",
        HERE / "planner" / "planner_h11.py")
AUTOSCALERS = {"scaledobject": "scaledobject.keda.sh", "hpa": "hpa",
               "vpa": "verticalpodautoscaler.autoscaling.k8s.io"}
CHECKPOINT = "verticalpodautoscalercheckpoint.autoscaling.k8s.io"
BEGIN, END = "-----BEGIN H11 LOAD-----", "-----END H11 LOAD-----"
SERIES = {"arrivals": RATE_QUERY, "waiting": WAITING_QUERY, "served": "sum(rate(cpuburn_requests_total[30s]))",
          "service_cpu": 'sum(rate(container_cpu_usage_seconds_total{container="cpuburn"}[30s]))',
          "load_cpu": 'sum(rate(container_cpu_usage_seconds_total{container="k6"}[30s]))',
          "planner_cpu": 'sum(rate(container_cpu_usage_seconds_total{container="planner"}[30s]))'}
COUNT_TOLERANCE, MAX_GAP_S = 0.01, 30.0
LATE_START_S = 90.0                  # a controller's first word comes at the latest so long after the load's start
MAX_ERRORS = 2


def until(done: Callable[[], bool], within_s: float, what: str) -> None:
    end = time.time() + within_s
    while not done():
        if time.time() > end:
            raise RuntimeError(f"not within {within_s:.0f} s: {what}")
        time.sleep(1.0)


def items(kind: str) -> list[dict]:
    return json.loads(kubectl("-n", NAMESPACE, "get", kind, "-o", "json"))["items"]


def labelled(pods: Sequence[Mapping], name: str) -> list[Mapping]:
    return [p for p in pods if (p["metadata"].get("labels") or {}).get(NAME) == name]


def clear() -> None:
    for kind in (AUTOSCALERS["scaledobject"], AUTOSCALERS["hpa"], AUTOSCALERS["vpa"], CHECKPOINT):
        kubectl("-n", NAMESPACE, "delete", kind, "--all", "--ignore-not-found", "--wait=true", "--timeout=120s")
    kubectl("-n", NAMESPACE, "delete", "deployment", "planner", "--ignore-not-found", "--wait=true")
    kubectl("-n", NAMESPACE, "scale", "deployment", SERVICE, "--replicas=0")
    kubectl("-n", NAMESPACE, "delete", "pods", "-l", f"{NAME}={SERVICE}", "--ignore-not-found", "--wait=true",
            "--timeout=180s")                                    # the dead ones too: nothing else removes them

    def gone() -> bool:
        pods = items("pods")
        return not labelled(pods, "planner") and not labelled(pods, SERVICE)
    until(gone, GONE_S, "the last arm's pods are gone")
    kubectl("-n", "kube-system", "rollout", "restart", f"deployment/{RECOMMENDER}")
    kubectl("-n", "kube-system", "rollout", "status", f"deployment/{RECOMMENDER}", "--timeout=300s")
    until(lambda: seen_rate() == 0.0, GONE_S, "the last load has left the window of the rate")


def condition(pod: Mapping, name: str) -> bool:
    return any(c["type"] == name and c["status"] == "True" for c in pod.get("status", {}).get("conditions", []))


def held(pod: Mapping) -> float:
    """The cores that the kubelet has given the pod; those it asks for until it says so."""
    asked = next(c for c in pod["spec"]["containers"] if c["name"] == SERVICE)["resources"]
    given = [c["resources"] for c in pod["status"].get("containerStatuses", [])
             if c["name"] == SERVICE and (c.get("resources") or {}).get("requests")]
    return cpu_cores((given or [asked])[0]["requests"]["cpu"])


def reading(t: float, pods: Sequence[Mapping]) -> dict:
    """What the service is at time t. Pods that the node refused (phase Failed) stay on the API's list: they are
    counted as dead and cost nothing. In the first pilot they were counted as pods that cost."""
    here = [p for p in labelled(pods, SERVICE) if not p["metadata"].get("deletionTimestamp")]
    living = [p for p in here if p.get("status", {}).get("phase") in ("Pending", "Running")]
    return {"t": t, "pods": len(living), "ready": sum(condition(p, "Ready") for p in living),
            "cores": sum(held(p) for p in living if condition(p, "PodScheduled")), "dead": len(here) - len(living)}


def begin(pods: int, cores: float) -> None:
    cpu = {"cpu": f"{round(cores * 1000)}m"}
    spec = {"containers": [{"name": SERVICE, "resources": {"requests": cpu, "limits": cpu}}]}
    kubectl("-n", NAMESPACE, "patch", "deployment", SERVICE, "--type", "strategic", "-p",
            json.dumps({"spec": {"replicas": pods, "template": {"spec": spec}}}))
    kubectl("-n", NAMESPACE, "rollout", "status", f"deployment/{SERVICE}", "--timeout=300s")
    found = reading(0.0, items("pods"))
    if found != {"t": 0.0, "pods": pods, "ready": pods, "cores": pods * cores, "dead": 0}:
        raise RuntimeError(f"the first allocation is not {pods} pods of {cores:g} cores but {found}")


def apply(objects: Sequence[Mapping]) -> None:
    """As JSON: in YAML the text 2e-05 of a planner's command line came out as a number (28 December, the first check
    of the machinery)."""
    if objects:
        kubectl("apply", "-f", "-", stdin=json.dumps({"apiVersion": "v1", "kind": "List", "items": list(objects)}))


def configmap(name: str, files: Mapping[str, str]) -> dict:
    return {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": name, "namespace": NAMESPACE},
            "data": dict(files)}


def put_planner(objects: Sequence[Mapping], calibration: Path) -> None:
    files = {path.name: path.read_text(encoding="utf-8") for path in (*CODE, calibration)}
    apply([configmap(PLANNER_CODE, files), *objects])
    kubectl("-n", NAMESPACE, "rollout", "status", "deployment/planner", "--timeout=180s")


def start_load(rates: Sequence[float], slo_s: float) -> str:
    """Send the demand; the Job's name. H8's Job runs the file rate.js of its ConfigMap: here that is load.js."""
    demand = {"step_s": queue_twin.DT_S, "rates": list(rates), "slo_s": slo_s, "max_vus": queue_twin.MAX_IN_FLIGHT}
    name = f"h11-load-{int(time.time())}"
    apply([configmap(LOAD_CODE, {"rate.js": (HERE / "load.js").read_text(encoding="utf-8"),
                                 "schedule.json": json.dumps(demand)}), hosted.smaller(live.k6_job)(name)])
    return name


def prometheus(path: str, **ask: object) -> list[dict]:
    raw = kubectl("get", "--raw", f"/api/v1/namespaces/{NAMESPACE}/services/prometheus:9090/proxy/api/v1/{path}?"
                  + urllib.parse.urlencode(ask))
    return json.loads(raw)["data"]["result"]


def seen_rate() -> float:
    found = prometheus("query", query=RATE_QUERY)
    return float(found[0]["value"][1]) if found else 0.0


def phase(pods: Sequence[Mapping], job: str) -> str | None:
    mine = [p for p in pods if job in (p["metadata"].get("labels") or {}).values()]
    return mine[0]["status"].get("phase") if mine else None


def watch(job: str, seconds: float, autoscalers: Sequence[Mapping]) -> tuple[list[dict], str, float | None]:
    """(the readings, how k6's pod ended, when the autoscalers were applied)."""
    readings, seen, applied, end = [], None, None, time.time() + seconds + OVERTIME_S
    while time.time() < end:
        pods, now = items("pods"), time.time()
        readings.append(reading(now, pods))
        if (ended := phase(pods, job)) in ("Succeeded", "Failed"):
            return readings, ended, applied
        if autoscalers and applied is None:
            if seen is None:
                seen = now if seen_rate() > 0 else None
            elif now - seen >= RATE_WINDOW_S:
                apply(autoscalers)
                applied = time.time()
        time.sleep(POLL_S)
    return readings, "timeout", applied


def load_summary(log: str) -> dict:
    """k6's summary. Every request counts: those that it sent and those that it could not send."""
    kept = {name: one["values"] for name, one in json.loads(log[log.index(BEGIN) + len(BEGIN):log.index(END)]).items()}
    sent, dropped = (int(kept.get(name, {}).get("count", 0)) for name in ("iterations", "dropped_iterations"))
    minutes = [kept[f"on_time{{minute:{m}}}"] for m in range(len(kept)) if f"on_time{{minute:{m}}}" in kept]
    return {"requests": sent + dropped, "dropped": dropped, "on_time": int(kept["on_time"]["passes"]),
            "began": kept["began_ms"]["value"] / 1000.0, "latency_ms": kept["latency"],
            "minutes": [[int(m["passes"]), int(m["fails"])] for m in minutes]}


def core_seconds(readings: Sequence[Mapping], start: float, end: float) -> float:
    """The cores held between start and end, each reading holding until the next."""
    times = [r["t"] for r in readings[1:]] + [math.inf]
    return sum(r["cores"] * max(0.0, min(end, until_t) - max(start, r["t"])) for r, until_t in zip(readings, times))


def decisions(log: str, start: float) -> dict:
    said = [json.loads(line) for line in log.splitlines() if line.startswith("{")]
    return {"decisions": [{**d, "t": round(d["t"] - start, 1)} for d in said if d["event"] == "decision"],
            "errors": sum(d["event"] == "error" for d in said)}


def series(start: float, end: float) -> dict:
    """Prometheus' view of the run: [seconds after the start, value] for each of SERIES."""
    out = {}
    for name, query in SERIES.items():
        found = prometheus("query_range", query=query, start=f"{start:.0f}", end=f"{end:.0f}", step=SERIES_S)
        out[name] = [[round(t - start), round(float(v), 4)] for t, v in found[0]["values"]] if found else []
    return out


def cpu_times() -> tuple[int, ...] | None:
    """The first line of /proc/stat: user, nice, system, idle, iowait, irq, softirq, steal, ..."""
    try:
        return tuple(int(x) for x in Path("/proc/stat").read_text(encoding="utf-8").split("\n")[0].split()[1:])
    except OSError:
        return None


def stolen(before: Sequence[int] | None, after: Sequence[int] | None) -> float | None:
    """The share of the processor's time that the host gave to others meanwhile."""
    if before is None or after is None:
        return None
    spent = [b - a for a, b in zip(before[:8], after[:8])]
    return spent[7] / max(1, sum(spent))


def too_early(first_s: float | None) -> list[str]:
    """A controller that speaks sooner than a window after the load's start has seen something else than this load."""
    return [f"the first decision came {first_s} s after the load's start, before a whole window of its rate"] \
        if first_s is not None and first_s < RATE_WINDOW_S else []


def problems(rec: Mapping) -> list[str]:
    """Why this run is not a measurement (empty: it is one)."""
    out = [] if rec["k6_job"] == "Succeeded" else [f"k6 ended with {rec['k6_job']}"]
    if not rec["load"]:
        return [*out, f"no summary of k6 ({rec['k6_error']})"]
    if abs(rec["requests"] / rec["planned"] - 1.0) > COUNT_TOLERANCE:
        out.append(f"{rec['requests']} requests, {rec['planned']:.0f} were planned")
    if rec["max_gap_s"] > MAX_GAP_S:
        out.append(f"a gap of {rec['max_gap_s']:.0f} s between two readings: the machine stood still")
    if rec["helper_restarts"]:
        out.append(f"the planner's pod restarted {rec['helper_restarts']} times")
    if rec["planner"]:
        due = int((rec["seconds"] - LATE_START_S) // queue_twin.lattice.PLAN_S)
        if len(rec["planner"]["decisions"]) < due:
            out.append(f"{len(rec['planner']['decisions'])} decisions, at least {due} were due")
        if rec["planner"]["errors"] > MAX_ERRORS:
            out.append(f"{rec['planner']['errors']} errors of the planner")
        out += too_early(min((d["t"] for d in rec["planner"]["decisions"]), default=None))
    return [*out, *(autoscaler_problems(rec) if rec["autoscalers"] else [])]


def autoscaler_problems(rec: Mapping) -> list[str]:
    status, out = rec["autoscalers"], []
    if rec["controllers_s"] is None or rec["controllers_s"] > LATE_START_S:
        out.append(f"the autoscalers started {rec['controllers_s']} s after the load")
    out += too_early(rec["controllers_s"])
    read = [m.get("external", {}).get("current", {}).get("averageValue", "0")
            for one in status["hpa"] for m in one.get("currentMetrics") or []]
    if not any(cpu_cores(value) > 0 for value in read):
        out.append("the HPA read no request rate from KEDA")
    advice = [c for one in status["vpa"]
              for c in (one.get("recommendation") or {}).get("containerRecommendations") or []]
    if rec["arm"] == "keda_vpa" and not advice:
        out.append("the VPA had no recommendation by the run's end")
    return out


def record(arm: str, demand: Mapping, plant: queue_twin.service_plant.Plant, seconds: float, job: str,
           watched: tuple[list[dict], str, float | None]) -> dict:
    """Read what the run has left behind, before the next one clears it away."""
    readings, ended, applied = watched
    try:
        load, error = load_summary(kubectl("-n", NAMESPACE, "logs", f"job/{job}")), ""
    except (LookupError, ValueError) as err:
        load, error = None, f"{type(err).__name__}: {err}"[:200]
    start = load["began"] if load else readings[0]["t"]
    planner = arm in seven_arms.PLANNERS
    cost = core_seconds(readings, start, start + seconds) / 3600.0 * plant.price_core_hr
    late = load["requests"] - load["on_time"] if load else 0
    status = {name: [i.get("status", {}) for i in items(kind)] for name, kind in AUTOSCALERS.items()}
    rec = {"k6_job": ended, "k6_error": error, "load": load, "start": start,
           "planned": sum(round(r * 60) for r in demand["rates"]) / 60 * queue_twin.DT_S,
           "requests": load["requests"] if load else 0, "late": late, "cost": cost, "J": cost + seven_arms.KAPPA * late,
           "max_gap_s": max((b["t"] - a["t"] for a, b in zip(readings, readings[1:])), default=0.0),
           "controllers_s": None if applied is None else round(applied - start, 1),
           "helper_restarts": sum(c["restartCount"] for p in labelled(items("pods"), "planner")
                                  for c in p["status"].get("containerStatuses", [])),
           "planner": decisions(kubectl("-n", NAMESPACE, "logs", "deployment/planner", "--tail=-1"), start)
           if planner else None,
           "autoscalers": status if arm.startswith("keda") else None, "series": series(start, start + seconds),
           "readings": [[round(r["t"] - start, 1), *(r[k] for k in ("pods", "ready", "cores", "dead"))]
                        for r in readings]}
    return rec


def run(arm: str, setting: Sequence[float], demand: Mapping, plant: queue_twin.service_plant.Plant,
        calibration: Path) -> dict:
    """One run from an empty service to its record. Trouble on the way is kept as the run's problem."""
    seconds, job, before = len(demand["rates"]) * queue_twin.DT_S, None, cpu_times()
    rec = {"arm": arm, "setting": list(setting), "demand": {k: v for k, v in demand.items() if k != "rates"},
           "seconds": seconds}
    try:
        clear()
        begin(*seven_arms.first(arm, tuple(setting)))
        made = seven_arms.objects(arm, tuple(setting), plant)
        late = [o for o in made if o["kind"] in ("ScaledObject", "VerticalPodAutoscaler")]
        put_planner([o for o in made if o not in late], calibration)
        time.sleep(SETTLE_S)
        job = start_load(demand["rates"], plant.slo_s)
        rec |= record(arm, demand, plant, seconds, job, watch(job, seconds, late))
        rec |= {"stolen": stolen(before, cpu_times())}
        return {**rec, "problems": problems(rec)}
    except Exception as err:          # whatever it was, the record says it and the campaign goes on elsewhere
        if job:                       # a load that still runs would load the next arm
            kubectl("-n", NAMESPACE, "delete", "job", job, "--wait=true", check=False)
        return {**rec, "problems": [f"{type(err).__name__}: {err}"[:400]]}
