"""The twin that holds every request (programme 2, H11).

research/hvpa/twin.py judges every step by itself: what the pods could not serve is gone when the next step begins. In
the live pilot it waited, and that twin's order of the arms was wrong. Here every request is served or lost:

  load      requests at even distances, at the rate that the demand has in each step, as k6 sends them. Each goes to a
            pod drawn at random among those that serve, as kube-proxy sends it. A request beyond MAX_IN_FLIGHT at once
            is dropped, as k6 drops it;
  pod       shares its cores equally among the requests it holds, and none gets more than one core. Every request needs
            the CPU time that the calibration measured, on a node that gets slower as more of its cores are in use
            (service_plant.Plant.eta);
  cluster   twin.Cluster: scheduling, in-place resizes, pods that do not fit. A new pod serves one step later. A pod
            that is taken away loses what it holds;
  late      an answer after the SLO, a lost or dropped request, and one that still waits at the end.

The arms: a fixed plan; KEDA on the request rate, alone or beside the VPA; and the planners of planner/outlook.py, which
know what their pod knows: the rate of the last 30 s, the requests in the service, the pods that serve, the pods that
were asked for, and the CPU that they themselves asked for last.
"""

from __future__ import annotations

import math
import sys
from collections import deque
from pathlib import Path
from typing import Iterator, NamedTuple, Protocol

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for p in (HERE / "planner", HERE.parent / "hvpa_hosted", REPO / "research" / "hvpa", REPO / "research" / "comparators"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import k8s_hpa  # noqa: E402
import lattice  # noqa: E402
import outlook  # noqa: E402
import service_plant  # noqa: E402
import twin  # noqa: E402
import workloads  # noqa: E402
from four_arms import changed  # noqa: E402

DT_S, STEPS = twin.DT_S, 240            # a run lasts 40 minutes
INITIAL, KAPPA = twin.INITIAL, lattice.KAPPA
MAX_IN_FLIGHT = 400                     # rate.js's maxVUs
STARTUP_S = DT_S                        # live 3 to 5 s, and the endpoints after that
WINDOW = 3                              # steps in the rate that KEDA and the planners read
FIRST_S = 40.0                          # when a controller starts: the load is seen after a scrape, then 30 s
SEED = 20261228


class View(NamedTuple):
    """What an arm can read at the start of a step."""
    now: float
    rate: float                         # requests/s over the last 30 s
    waiting: int                        # requests in the service
    usage: dict                         # pod -> cores it used in the last step


class Arm(Protocol):
    def start(self, cl: twin.Cluster) -> None: ...

    def act(self, cl: twin.Cluster, view: View, plant: service_plant.Plant) -> None: ...


class Held:
    """The requests that one pod holds. All need the same work, so they end in the order in which they came."""

    __slots__ = ("done", "now", "line", "used", "answered")

    def __init__(self, now: float) -> None:
        self.done, self.now = 0.0, now   # the work that a request would have had that was there from the start
        self.line: deque[tuple[float, float]] = deque()          # (`done` at which it is served, when it came)
        self.used, self.answered = 0.0, []                       # core-seconds; seconds from arrival to answer

    def take(self, t: float, work_s: float) -> None:
        self.line.append((self.done + work_s, t))

    def serve(self, until: float, cores: float, speed: float) -> None:
        """Serve with `cores` cores, each doing `speed` seconds of work per second."""
        line, now, done = self.line, self.now, self.done
        while line:
            n = len(line)
            share = cores / n if n > cores else 1.0
            end = now + (line[0][0] - done) / (share * speed)
            if end > until:
                done += (until - now) * share * speed
                self.used += (until - now) * share * n
                break
            self.used += (end - now) * share * n
            now, (done, came) = end, line.popleft()
            self.answered.append(end - came)
        self.now, self.done = until, done


class Arrivals:
    """Requests at even distances, whatever the steps."""

    def __init__(self) -> None:
        self.due = 0.0

    def within(self, start: float, rate: float) -> Iterator[float]:
        before, self.due = self.due, self.due + rate * DT_S
        for n in range(math.floor(before + 1e-9) + 1, math.floor(self.due + 1e-9) + 1):
            yield start + min(DT_S, max(0.0, (n - before) / rate))


def first_pods(cpu: float) -> int:
    """How many pods of `cpu` cores have as many cores together as the initial allocation."""
    return max(1, round(math.prod(INITIAL) / cpu))


class Fixed:
    """r pods of c cores each, whatever comes."""

    def __init__(self, r: int, c: float) -> None:
        self.r, self.c = r, c

    def start(self, cl: twin.Cluster) -> None:
        cl.start(self.r, self.c)

    def act(self, cl: twin.Cluster, view: View, plant: service_plant.Plant) -> None:
        return


class Keda:
    """KEDA on the request rate. The HPA syncs every 15 s, and KEDA asks Prometheus anew each time (its 30 s polling is
    for the step from no pod to one; scale_handler.go, GetScaledObjectMetrics). Chosen beforehand are the size of the
    first pods, `share` (the target, of what one such pod can serve) and `window_s` (how long the HPA waits before it
    takes a pod away: stabilizationWindowSeconds, 300 by default). The rest of its behaviour is the default.

    With `vpa` the Vertical Pod Autoscaler sets the CPU beside it, as in twin.HpaVpa: new pods come at its target, and
    every minute it resizes those that are outside its bounds. Neither autoscaler knows of the other."""

    def __init__(self, plant: service_plant.Plant, cpu: float, share: float, window_s: float,
                 vpa: bool = False) -> None:
        self.cpu, self.target_rps, self.window_s = cpu, share * plant.capacity_rps(cpu), window_s
        self.pods = first_pods(cpu)
        # The HPA's controller writes the present number of pods down as its first recommendation (horizontal.go,
        # recordInitialRecommendation): a new HPA takes no pod away before its window has passed
        self.history = k8s_hpa.PoolHistory(recommendations=((0.0, self.pods),))
        self.sizes = twin.vpa.Recommender(min_allowed=min(plant.cpu_levels), max_allowed=max(plant.cpu_levels),
                                          **twin.vpa.SETTINGS["default"]) if vpa else None

    def start(self, cl: twin.Cluster) -> None:
        cl.start(self.pods, self.cpu)

    def act(self, cl: twin.Cluster, view: View, plant: service_plant.Plant) -> None:
        age = view.now - FIRST_S
        if age < 0:
            return
        if self.sizes and twin.ticks(age, twin.vpa.UPDATER_INTERVAL_S):
            self.resize(cl, view)
        if twin.ticks(age, twin.HPA_SYNC_S):
            at, now = math.ceil(age / twin.HPA_SYNC_S - twin.EPS) * twin.HPA_SYNC_S, len(cl.pods)
            wanted = k8s_hpa.metric_recommendation(now, view.rate / max(1, now) / self.target_rps)
            stable, history = k8s_hpa.stabilize(self.history, at, now, wanted, down_window=self.window_s)
            n = k8s_hpa.rate_limited(history, at, now, stable, lattice.RMIN, lattice.RMAX)
            self.history = k8s_hpa.record_event(history, at, now, n)
            advised = self.sizes.recommend() if self.sizes else None
            cl.scale_to(n, advised.target if advised else self.cpu, view.now)

    def resize(self, cl: twin.Cluster, view: View) -> None:
        for pod in cl.pods:
            if pod in view.usage:
                self.sizes.add_sample(view.usage[pod], view.now)
        advised = self.sizes.recommend()
        cores, ages = [p.cpu for p in cl.pods], [view.now - p.created_s for p in cl.pods]
        for i in twin.vpa.pods_to_update(cores, ages, advised):
            cl.resize(cl.pods[i], advised.target, view.now)


class Planner:
    def __init__(self, way: str, remembers: bool, width: int, headroom: float, kappa: float = KAPPA) -> None:
        self.way, self.remembers, self.width, self.headroom, self.kappa = way, remembers, width, headroom, kappa
        self.cpu: float | None = None
        self.log: list[dict] = []

    def start(self, cl: twin.Cluster) -> None:
        cl.start(*INITIAL)

    def choose(self, plant: service_plant.Plant, seen: outlook.Seen) -> tuple[outlook.Pair, dict]:
        return outlook.decide(plant, seen, self.width, self.way, self.remembers, self.kappa)

    def act(self, cl: twin.Cluster, view: View, plant: service_plant.Plant) -> None:
        if view.now < FIRST_S or (view.now - FIRST_S) % lattice.PLAN_S or not cl.pods:
            return
        r, c = len(cl.pods), self.cpu if self.cpu is not None else cl.pods[0].cpu
        seen = outlook.Seen(view.rate * self.headroom, view.waiting, len(cl.serving(view.now)), r, c)
        (pods, cores), info = self.choose(plant, seen)
        self.log.append({"t_s": view.now, **seen._asdict(), "next": (pods, cores), **info})
        self.cpu = cores
        if pods < r:                                             # CPU is freed first, as the pod does it
            cl.scale_to(pods, cores, view.now)
        for grow in (False, True):
            if grow and pods > r:
                cl.scale_to(pods, cores, view.now)
            for pod in list(cl.pods) if (cores > c) is grow else ():
                cl.resize(pod, cores, view.now)


def demand(shape: str, sigma: float, seed: int, plant: service_plant.Plant, share: float) -> np.ndarray:
    """requests/s in every step: a shape of research/hvpa/workloads.py on `share` of H8's base rate, with its noise."""
    rng = np.random.default_rng([SEED, round(sigma * 100), workloads.all_shapes().index(shape), seed])
    level = workloads.shape(shape, share * workloads.base_rps(plant), STEPS)
    return np.round(workloads.noisy(level, sigma, rng), 4)


def rate_seen(rates: np.ndarray, k: int) -> float:
    """The rate of the last 30 s at the start of step k."""
    return float(np.mean(rates[max(0, k - WINDOW):k])) if k else float(rates[0])


def _step(serving: dict, arrivals: list[float], targets: list[int], speed: float, work_s: float) -> int:
    """Send one step's requests to the pods that serve; how many were dropped."""
    pods, dropped, held = list(serving.items()), 0, in_flight(serving)
    for t, target in zip(arrivals, targets):
        pod, h = pods[target]
        before = len(h.line)
        h.serve(t, pod.cpu, speed)
        held -= before - len(h.line)
        if held >= MAX_IN_FLIGHT:        # the other pods may have answered since they were last looked at
            for other, o in pods:
                o.serve(t, other.cpu, speed)
            held = in_flight(serving)
            if held >= MAX_IN_FLIGHT:
                dropped += 1
                continue
        h.take(t, work_s)
        held += 1
    return dropped


def in_flight(pods: dict) -> int:
    return sum(len(h.line) for h in pods.values())


def run(arm: Arm, plant: service_plant.Plant, rates: np.ndarray, seed: int, kappa: float = KAPPA) -> dict:
    """One run: J, its two parts, and the requests in the service, the pods and their cores at every step."""
    rng, source = np.random.default_rng([SEED, seed]), Arrivals()
    pods: dict[twin.Pod, Held] = {}
    kept: dict[str, list] = {"waiting": [], "pods": [], "cores": []}
    late = dropped = lost = requests = 0
    cost, usage = 0.0, {}
    cl = twin.Cluster(node_cpu=plant.node_cpu)
    with changed((twin, "STARTUP_S", STARTUP_S)):
        arm.start(cl)
        for k, rate in enumerate(rates):
            now = k * DT_S
            arm.act(cl, View(now, rate_seen(rates, k), in_flight(pods), usage), plant)
            cl.tick(now)
            here = set(cl.pods)
            for pod in [p for p in pods if p not in here]:
                gone = pods.pop(pod)
                lost, late = lost + len(gone.line), late + sum(s > plant.slo_s for s in gone.answered)
            serving = {p: pods.setdefault(p, Held(now)) for p in cl.serving(now)}
            speed = plant.eta(plant.efficiency_total([p.cpu for p in serving])) if serving else 1.0
            came = list(source.within(now, float(rate))) if rate > 0 else []
            requests += len(came)
            before = {p: h.used for p, h in serving.items()}
            if serving:
                dropped += _step(serving, came, rng.integers(len(serving), size=len(came)).tolist(), speed,
                                 plant.cpu_per_request_s)
            else:
                lost += len(came)
            for pod, h in serving.items():
                h.serve(now + DT_S, pod.cpu, speed)
            usage = {p: (h.used - before[p]) / DT_S for p, h in serving.items()}
            cost += cl.scheduled_cpu() * DT_S / 3600.0 * plant.price_core_hr
            for name, value in (("waiting", in_flight(pods)), ("pods", len(cl.pods)), ("cores", cl.scheduled_cpu())):
                kept[name].append(value)
    late += sum(s > plant.slo_s for h in pods.values() for s in h.answered) + in_flight(pods) + dropped + lost
    return {"J": cost + kappa * late, "cost": cost, "late": late, "requests": requests, "dropped": dropped,
            "lost": lost, "attainment": 1.0 - late / requests if requests else math.nan, **kept}
