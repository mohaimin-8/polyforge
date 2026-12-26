"""A queue with memory on a shared host: the testbed model that WP11c validates (programme 2).

The simulator's step model (research/jcac_sim/model.py) leaves out two things
the testbed has, as WP11 and WP11b showed (VALIDATION.md, VALIDATION_V2.md,
COUPLING.md):

  memory       a request that finds every slot taken waits, and what a busy
               spell leaves behind is served after it. The step model forgets
               each step's overload at the end of the step.
  shared host  the pods share one processor, so every busy pod slows the rest.

Two forms of one model, with the same parameters (queue_fit.py fits them to the
short calibration, calibrate_queue.py):

  requests  `simulate`: every request of a cell. Envoy picks its pod: two
            draws among the tier's pods, with replacement as in Envoy's source
            (least_request_lb.cc, unweightedHostPickNChoices), the second one
            only if it holds fewer requests. The pod serves first come, first
            served, `slots` at a time; k requests in service share k ** theta
            times the speed that one has alone; and a pod's speed is multiplied
            by exp(gamma x the cores that other pods keep busy). A request
            still unanswered after `timeout_s` leaves, as k6's client does.
  steps     `fluid`: the same laws for the number of requests in each tier,
            without chance: a step's arrivals come evenly over it and fill the
            tier's pods evenly. A request waits until fewer than all slots are
            ahead of it, and is then served at the speed of the crowd it finds
            there, itself included. This needs nothing but counts per step, so
            a campaign of whole days can run it.

The sizes of single requests are not known in advance: `simulate` is given
draws from the calibration's requests, `fluid` their lognormal spread.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Mapping, Protocol, Sequence

import numpy as np

SLOTS = 4            # llama-server --parallel (testbed/k8s/mode-b/llama.yaml)
TIMEOUT_S = 120.0    # run_cells.K6_ENV REQUEST_TIMEOUT
HIT_S = 0.003        # what the gateway takes to answer from its cache
STEP_S = 10          # cell_schedules.mk.BIN_S
CORES = {"small": 1, "mid": 2}
LONE_WORK_LEFT_S = 1e-9


@dataclass(frozen=True)
class Tier:
    """One tier's pods, all alike."""
    l0_s: float                  # mean seconds a request takes alone in a pod, nothing else running
    theta: float                 # k requests in service run together at k ** theta times one's speed
    cores: int                   # cores a pod with work keeps busy
    sizes: tuple[float, ...]     # sizes of the calibration's requests, relative to their mean

    @property
    def sigma(self) -> float:
        """Spread of the sizes' logarithms."""
        return float(np.std(np.log(self.sizes)))

    def speed(self, k: float) -> float:
        """How fast a pod works with k requests in service, one alone being 1. Below one it is idle at times."""
        return k ** self.theta if k > 1.0 else k

    def service_s(self, k: float) -> float:
        """Mean seconds a request takes in service with k in its pod."""
        return self.l0_s * k / self.speed(k)


@dataclass(frozen=True)
class Plant:
    tiers: Mapping[str, Tier]
    gamma: float                 # change of a pod's log speed per core that other pods keep busy
    slots: int = SLOTS
    timeout_s: float = TIMEOUT_S
    hit_s: float = HIT_S


@dataclass(frozen=True)
class Request:
    t: float                     # arrival, seconds
    tier: str
    size: float                  # relative to the tier's mean


class Cache(Protocol):
    def hit(self, i: int, now: float) -> bool: ...

    def store(self, i: int, now: float) -> None: ...


class NoCache:
    def hit(self, i: int, now: float) -> bool:
        return False

    def store(self, i: int, now: float) -> None:
        return None


class _Pod:
    def __init__(self, name: str, tier: Tier) -> None:
        self.name, self.tier = name, tier
        self.serving: dict[int, float] = {}      # request -> seconds of lone work left
        self.waiting: deque[int] = deque()

    def __len__(self) -> int:
        return len(self.serving) + len(self.waiting)


class _Run:
    """The event loop of one run: arrivals, completions and time-outs in order."""

    def __init__(self, requests: Sequence[Request], pods: Mapping[str, int], plant: Plant,
                 rng: np.random.Generator, cache: Cache) -> None:
        self.requests, self.plant, self.rng, self.cache = requests, plant, rng, cache
        self.pods = {name: [_Pod(name, plant.tiers[name]) for _ in range(n)] for name, n in pods.items()}
        self.all = [p for group in self.pods.values() for p in group]
        self.latency = [math.nan] * len(requests)
        self.hits = [False] * len(requests)
        self.home: dict[int, _Pod] = {}          # requests in the system, in order of arrival
        self.now = 0.0

    def speeds(self) -> list[float]:
        """Per pod, the speed of each of its requests in service (1 = alone)."""
        busy = sum(p.tier.cores for p in self.all if p.serving)
        out = []
        for p in self.all:
            k = len(p.serving)
            others = self.plant.gamma * (busy - p.tier.cores)
            out.append(p.tier.speed(k) / k * math.exp(others) if k else 0.0)
        return out

    def next_completion(self, speeds: Sequence[float]) -> tuple[float, int]:
        best, who = math.inf, -1
        for p, v in zip(self.all, speeds):
            if p.serving:
                i = min(p.serving, key=p.serving.__getitem__)
                at = self.now + p.serving[i] / v
                if at < best:
                    best, who = at, i
        return best, who

    def next_timeout(self) -> tuple[float, int]:
        for i in self.home:                      # the earliest arrival still here
            return self.requests[i].t + self.plant.timeout_s, i
        return math.inf, -1

    def advance(self, to: float, speeds: Sequence[float]) -> None:
        dt = to - self.now
        for p, v in zip(self.all, speeds):
            for i in p.serving:
                p.serving[i] = max(LONE_WORK_LEFT_S, p.serving[i] - dt * v)
        self.now = to

    def pick(self, group: Sequence[_Pod]) -> _Pod:
        """Envoy's LEAST_REQUEST with two choices."""
        first, second = (group[int(self.rng.integers(len(group)))] for _ in range(2))
        return second if len(second) < len(first) else first

    def arrive(self, i: int) -> None:
        r = self.requests[i]
        if self.cache.hit(i, r.t):
            self.latency[i], self.hits[i] = self.plant.hit_s, True
            return
        pod = self.pick(self.pods[r.tier])
        self.home[i] = pod
        pod.waiting.append(i)
        self.fill(pod)

    def fill(self, pod: _Pod) -> None:
        while pod.waiting and len(pod.serving) < self.plant.slots:
            i = pod.waiting.popleft()
            pod.serving[i] = self.requests[i].size * pod.tier.l0_s

    def leave(self, i: int, latency: float) -> None:
        pod = self.home.pop(i)
        self.latency[i] = latency
        if i in pod.serving:
            del pod.serving[i]
        else:
            pod.waiting.remove(i)
        self.fill(pod)

    def run(self) -> tuple[list[float], list[bool]]:
        order = sorted(range(len(self.requests)), key=lambda i: self.requests[i].t)
        coming = deque(order)
        while coming or self.home:
            speeds = self.speeds()
            done_at, done = self.next_completion(speeds)
            out_at, out = self.next_timeout()
            due = self.requests[coming[0]].t if coming else math.inf
            if due < min(done_at, out_at):
                self.advance(due, speeds)
                self.arrive(coming.popleft())
            elif done_at <= out_at:
                self.advance(done_at, speeds)
                self.leave(done, done_at - self.requests[done].t)
                self.cache.store(done, done_at)
            else:
                self.advance(out_at, speeds)
                self.leave(out, math.inf)
        return self.latency, self.hits


def simulate(requests: Sequence[Request], pods: Mapping[str, int], plant: Plant, rng: np.random.Generator,
             cache: Cache | None = None) -> tuple[list[float], list[bool]]:
    """Every request's latency in seconds (inf: it timed out) and whether the cache answered it."""
    return _Run(requests, pods, plant, rng, cache or NoCache()).run()


def lognormal_cdf(x: float, mean: float, sigma: float) -> float:
    """P(X <= x) of a lognormal with this mean and this spread of its logarithm."""
    if x <= 0:
        return 0.0
    if sigma <= 0:
        return float(mean <= x)
    mu = math.log(mean) - 0.5 * sigma * sigma
    return 0.5 * (1.0 + math.erf((math.log(x) - mu) / (sigma * math.sqrt(2.0))))


@dataclass(frozen=True)
class Slice:
    """Requests that arrived together in the step form: their number, and the certain wait and the mean
    service time of each. Where the two together pass the time-out, the client has left without an answer."""
    tier: str
    t: float
    n: float
    wait_s: float
    service_s: float


def _pool_speed(tier: Tier, pods: int, n: float, slots: int) -> float:
    """Requests per second that a tier's pods finish with n requests spread evenly over them, no other pod busy."""
    return pods * tier.speed(min(n / pods, slots)) / tier.l0_s


@dataclass
class _Flow:
    """One tier of the step form: cumulative arrivals and departures at every sub-step."""
    tier: Tier
    pods: int
    arrivals: np.ndarray         # requests per sub-step
    inside: float = 0.0

    def __post_init__(self) -> None:
        self.came, self.left, self.slowdown = [0.0], [0.0], []

    def busy_cores(self) -> float:
        return self.tier.cores * min(self.inside, self.pods)

    def move(self, s: int, dt: float, plant: Plant, busy: float) -> None:
        own = self.tier.cores * min(1.0, self.inside)
        slowdown = math.exp(-plant.gamma * max(0.0, busy - own))
        new = float(self.arrivals[s]) if s < len(self.arrivals) else 0.0
        out = min(self.inside + new, _pool_speed(self.tier, self.pods, self.inside, plant.slots) / slowdown * dt)
        came, left = self.came[-1] + new, self.left[-1] + out
        late = s + 1 - round(plant.timeout_s / dt)
        if late > 0:                             # whoever came more than timeout_s ago has gone
            left = max(left, self.came[late])
        self.came.append(came)
        self.left.append(left)
        self.slowdown.append(slowdown)
        self.inside = max(0.0, came - left)

    def slices(self, name: str, dt: float, plant: Plant) -> list[Slice]:
        """The wait and the service time of each sub-step's arrivals, those of the request in their middle."""
        came, left = np.asarray(self.came), np.asarray(self.left)
        room, last = plant.slots * self.pods, len(self.slowdown) - 1
        out = []
        for s, n in enumerate(self.arrivals):
            if n <= 0:
                continue
            ahead = 0.5 * (came[s] + came[s + 1])
            enters = min(max(s, int(np.searchsorted(left, ahead - room))), last)
            crowd = min(came[enters] - left[enters] + 1.0, room) / self.pods
            out.append(Slice(name, (s + 0.5) * dt, float(n), (enters - s - 0.5) * dt if enters > s else 0.0,
                             self.tier.service_s(crowd) * self.slowdown[enters]))
        return out


def fluid(misses: Mapping[str, Sequence[float]], pods: Mapping[str, int], plant: Plant, dt: float = 0.5) -> list[Slice]:
    """The step form: `misses` holds each tier's requests per STEP_S step, spread evenly over the step."""
    per = round(STEP_S / dt)
    flows = {t: _Flow(plant.tiers[t], pods[t], np.repeat(np.asarray(m, dtype=float) / per, per))
             for t, m in misses.items()}
    s, steps = 0, max(len(f.arrivals) for f in flows.values())
    while s < steps or any(f.inside > 1e-6 for f in flows.values()):
        busy = sum(f.busy_cores() for f in flows.values())
        for f in flows.values():
            f.move(s, dt, plant, busy)
        s += 1
    return [x for name, f in flows.items() for x in f.slices(name, dt, plant)]
