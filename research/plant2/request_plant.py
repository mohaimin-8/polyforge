"""H10's plant with every request followed by itself (programme 2, a check of H10).

memory_plant.py leaves chance out: the requests of a step arrive evenly over it and are served as one stream. On the
testbed that law missed the measured attainment by a median 33.8 %, and the law that follows every request, batch by
batch, by 2.5 % (WP11c, testbed/validation/VALIDATION_V3.md and batch_sim.py). This module puts the rules of the second
under H10's tenants, prices and planners:

  - a step has as many requests as on H10's plant, and they come at random moments;
  - the cache answers each of them with the hit rate's chance;
  - each has a size of its own, from the lognormal law that the plant has for latencies, with a mean of one;
  - it goes to the less loaded of two replicas picked at random, and waits there for one of the replica's SLOTS;
  - a replica reads the prompt of a request that gets a slot at once, and until it has, no other answer advances;
  - between prompts its k requests in service advance together, and a replica kept at k finishes as many per second as
    on H10's plant;
  - one that is not answered after TIMEOUT_S leaves;
  - a replica that is taken away, or whose pool changes its tier, finishes what it serves. What waits there goes to
    the pool's other replicas.

H10's constants say how fast a replica is, not which part of that is reading. Here prompts hold up their replica for as
long as they can without a full replica's answers advancing faster than a lone one (`reading_s`): 2, 36 and 61 ms for a
request of mean size on the three tiers, 7 %, 50 % and 56 % of a full replica's time. On cards of the same kind 50 %
and 52 % were measured for the middle and the large tier's models (testbed/gpu/rehearsal). `reading` = 0 leaves the
prompts out: then the requests in service share the replica's speed evenly.

Tokens are not counted: an answer advances steadily and not in batches of some 50 ms, and a request does not wait for
the end of the batch under way. For answers of many tokens batch_sim.py gives the same latencies (a test compares them).

The planners see what they saw in H10: the step's demand, the hit rate of the cache's size, and the line, now counted
instead of computed. Those that remember still plan with the law of memory_plant.py, so their model leaves out the
chance and the prompts that the plant has.

What is random about a request, its two picks included, follows from the run's demand seed, the tenant and the step.
So every arm meets the same requests.

    with request_plant.installed(load=16):
        result = arms.execute("joint", params, run, "enforced")
"""

from __future__ import annotations

import heapq
import math
import sys
import zlib
from collections import deque
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Iterator, Mapping, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "jcac_sim")]
import memory_plant as mp  # noqa: E402
import model  # noqa: E402
import simulate  # noqa: E402
from memory_plant import DT_S, KIND, PER_STEP, SLOTS, STEP_S, TIMEOUT_S  # noqa: E402

Arrival = tuple[float, float, float, float]     # moment, size, and two numbers in [0, 1) that pick its replicas


@lru_cache(maxsize=1024)                        # the tenant-steps of one run
def drawn(seed: int, tenant: str, step: int, n: int, sigma: float) -> tuple[np.ndarray, np.ndarray]:
    """For each of a step's requests its moment within the step, in order, its size and its two picks; and the number
    that the cache's hit rate is held against."""
    rng = np.random.default_rng([seed, zlib.crc32(tenant.encode()), step])
    moments, sizes = np.sort(rng.uniform(0.0, STEP_S, n)), rng.lognormal(-0.5 * sigma ** 2, sigma, n)
    requests, chance = np.column_stack([moments, sizes, rng.uniform(size=(n, 2))]), rng.uniform(size=n)
    for shared in (requests, chance):
        shared.flags.writeable = False
    return requests, chance


def target_of(config: model.TenantConfig) -> float:
    """The latency in seconds within which the tenant's requests are on time."""
    return model.SLO_BASE_MS["ai"] * model.SLO_CLASS_FACTOR[config.slo_class] / 1000.0


def reading_s(law: mp.Service) -> float:
    """For how long the prompt of a request of mean size holds up its replica."""
    return (law.time_s(SLOTS) - law.time_s(1)) / (SLOTS - 1)


class Replica:
    """A server that reads the prompts of new requests first and writes all answers under way together. `given` is what
    an answer that was there from the beginning would have got by `now`, in sizes, so a request of size x that enters
    at `given` is complete at `given` + x. `to_read` is the seconds of reading still to do."""

    __slots__ = ("read_s", "speed", "now", "given", "to_read", "ends", "line", "busy", "queued", "next_end")

    def __init__(self, law: mp.Service, now: float, reading: float) -> None:
        self.read_s = reading * reading_s(law)
        self.speed = [0.0, *(1.0 / (law.time_s(k) - k * self.read_s) for k in range(1, SLOTS + 1))]     # of one answer
        self.now, self.given, self.to_read, self.next_end = now, 0.0, 0.0, math.inf
        self.ends: list[tuple[float, int]] = []         # a heap: (where the request is complete, request)
        self.line: deque[int] = deque()
        self.busy = self.queued = 0

    def advance(self, to: float) -> None:
        read = min(self.to_read, to - self.now)
        self.to_read -= read
        self.given += self.speed[self.busy] * (to - self.now - read)
        self.now = to


class RequestLine(mp.Line):
    """One tenant's requests and replicas. The counts that planners read (`came`, `left`) are kept as H10's plant
    keeps them, twice a second."""

    def __init__(self, laws: Mapping[str, mp.Service], reading: float = 1.0) -> None:
        super().__init__()
        self.laws, self.reading = laws, reading
        self.open: list[Replica] = []
        self.closing: list[Replica] = []
        self.tier = ""
        self.born: list[float] = []
        self.size: list[float] = []
        self.picks: list[tuple[float, float]] = []
        self.of_step: list[int] = []
        self.latency: list[float] = []              # infinite for a request that gave up
        self.home: dict[int, Replica] = {}          # where the requests are that are still here
        self.serving: set[int] = set()
        self.order: deque[int] = deque()
        self.gone_at: list[float] = []
        self.targets: list[float] = []
        self.hits: list[int] = []                   # per step, how many the cache answered
        self.clock = 0.0

    @property
    def waiting(self) -> float:
        return float(sum(r.queued for r in self.open))

    # -- one event each ------------------------------------------------------
    def _schedule(self, r: Replica) -> None:
        while r.ends and self.home.get(r.ends[0][1]) is not r:
            heapq.heappop(r.ends)                   # it gave up in service
        r.next_end = r.now + r.to_read + (r.ends[0][0] - r.given) / r.speed[r.busy] if r.ends else math.inf

    def _enter(self, r: Replica, i: int) -> None:
        heapq.heappush(r.ends, (r.given + self.size[i], i))
        self.serving.add(i)
        r.busy += 1
        r.to_read += r.read_s * self.size[i]

    def _fill(self, r: Replica) -> None:
        """Who waits longest gets the free slots."""
        while r.busy < SLOTS and r.line:
            i = r.line.popleft()
            if self.home.get(i) is r:
                r.queued -= 1
                self._enter(r, i)
        self._schedule(r)

    def _send(self, i: int, now: float) -> None:
        pool, (first, second) = self.open, self.picks[i]
        a, b = pool[int(first * len(pool))], pool[int(second * len(pool))]
        r = b if b.busy + b.queued < a.busy + a.queued else a
        self.home[i] = r
        if r.busy < SLOTS:
            r.advance(now)
            self._enter(r, i)
            self._schedule(r)
        else:
            r.line.append(i)
            r.queued += 1

    def _finish(self, r: Replica) -> None:
        r.advance(r.next_end)
        i = heapq.heappop(r.ends)[1]
        del self.home[i]
        self.serving.discard(i)
        r.busy -= 1
        self.latency[i] = r.now - self.born[i]
        self.gone_at.append(r.now)
        self._fill(r)

    def _give_up(self, i: int, now: float) -> None:
        r = self.home.pop(i)
        self.latency[i] = math.inf
        self.gone_at.append(now)
        if i in self.serving:
            self.serving.discard(i)
            r.advance(now)
            r.busy -= 1
            self._fill(r)
        else:
            r.queued -= 1

    # -- a step --------------------------------------------------------------
    def set_pool(self, replicas: int, tier: str) -> None:
        """The pool from now on. The replicas that go hand on what waits there and finish what they serve."""
        keep = replicas if tier == self.tier else 0
        lost, self.open, self.tier = self.open[keep:], self.open[:keep], tier
        self.open += [Replica(self.laws[tier], self.clock, self.reading) for _ in range(replicas - len(self.open))]
        for r in lost:
            waiting = [i for i in r.line if self.home.get(i) is r]
            r.line.clear()
            r.queued = 0
            for i in waiting:
                self._send(i, self.clock)
        self.closing = [r for r in [*self.closing, *lost] if r.busy]

    def _next_give_up(self) -> float:
        while self.order and self.order[0] not in self.home:
            self.order.popleft()
        return self.born[self.order[0]] + TIMEOUT_S if self.order else math.inf

    def _run(self, coming: Sequence[Arrival], until: float) -> None:
        """Everything that happens before `until`, in order."""
        n, k, step = len(coming), 0, len(self.targets) - 1
        working = [*self.open, *self.closing]
        while True:
            due = coming[k][0] if k < n else math.inf
            end, who = math.inf, None
            for r in working:
                if r.next_end < end:
                    end, who = r.next_end, r
            quits = self._next_give_up()
            first = min(due, end, quits)
            if first >= until:
                break
            if end <= first:
                self._finish(who)
            elif quits <= first:
                self._give_up(self.order.popleft(), quits)
            else:
                i = len(self.born)
                self.born.append(due)
                self.size.append(coming[k][1])
                self.picks.append(coming[k][2:])
                self.of_step.append(step)
                self.latency.append(math.nan)
                self.order.append(i)
                self._send(i, due)
                k += 1
        self.clock = until

    def step(self, coming: Sequence[Arrival], replicas: int, tier: str, until: float) -> None:
        """One control step: the pool as it is decided, then its requests; the counts for the planners after it."""
        begin = self.clock
        self.set_pool(replicas, tier)
        self.gone_at.clear()
        self._run(coming, until)
        edges = begin + DT_S * np.arange(1, PER_STEP + 1)
        for counts, moments in ((self.came, [x[0] for x in coming]), (self.left, self.gone_at)):
            before = counts[-1]
            counts.extend((before + np.searchsorted(np.sort(moments), edges)).tolist())
        self.replicas.extend([replicas] * PER_STEP)
        self.tiers.extend([tier] * PER_STEP)

    def finish_all(self) -> None:
        """After the last step the pool stays as it is until everybody is answered or gone."""
        self.gone_at.clear()
        self._run((), math.inf)

    def on_time(self) -> np.ndarray:
        """Per step, how many of the requests that the replicas got were answered within the target."""
        steps, latency = np.array(self.of_step, dtype=int), np.array(self.latency)
        good = latency <= np.array(self.targets)[steps] if len(steps) else np.zeros(0, dtype=bool)
        return np.bincount(steps[good], minlength=len(self.targets))


class RequestPlant(mp.MemoryPlant):
    """The state of one run: a line per tenant."""

    def __init__(self, load: float = 1.0, seed: int = 0, reading: float = 1.0) -> None:
        super().__init__(load)
        self.seed, self.reading = seed, reading

    def arrivals(self, tenant: str, step: int, demand: model.Demand, cache_mb: int) -> tuple[int, np.ndarray]:
        """How many requests a step has, and those of them that the cache does not answer."""
        n = round(demand.rps.get(KIND, 0.0) * STEP_S * self.load)
        requests, chance = drawn(self.seed, tenant, step, n, self.sigma)
        return n, requests[chance >= model.hit_rate(cache_mb)]

    def serve(self, config: model.TenantConfig, state: model.TenantState, demand: model.Demand) -> None:
        """One step of a tenant's requests on the pool that `state` gives it."""
        if other := {k for k, rate in demand.rps.items() if rate > 0.0} - {KIND}:
            raise ValueError(f"the request plant serves {KIND} requests only, not {sorted(other)}")
        if config.tenant_id not in self.lines:
            self.lines[config.tenant_id] = RequestLine(self.services, self.reading)
        line, refused = self.lines[config.tenant_id], state.tier == "none"
        n, missed = self.arrivals(config.tenant_id, len(line.steps), demand, state.cache_mb)
        begin, target_s = line.clock, target_of(config)
        line.steps.append(mp.Step(float(n), n * model.hit_rate(state.cache_mb), target_s))  # what `seen` tells planners
        line.hits.append(n - len(missed))
        line.targets.append(target_s)
        coming = [] if refused else list(map(tuple, (missed + (begin, 0.0, 0.0, 0.0)).tolist()))
        tier = (line.tier or "small") if refused else state.tier
        line.step(coming, state.replicas, tier, begin + STEP_S)

    def evaluate(self, config: model.TenantConfig, state: model.TenantState, demand: model.Demand,
                 extra_ai_latency_ms: float = 0.0) -> model.StepMetrics:
        """MemoryPlant.evaluate, request by request."""
        self.serve(config, state, demand)
        return model.evaluate_step(config, state, demand, extra_ai_latency_ms)

    def late_shares(self, line: RequestLine) -> np.ndarray:
        """Per step, the share of its requests not answered on time."""
        line.finish_all()
        offered = np.array([x.offered for x in line.steps])
        with np.errstate(invalid="ignore", divide="ignore"):
            late = 1.0 - (np.array(line.hits) + line.on_time()) / offered
        return np.where(offered > 0.0, late, 0.0)


@contextmanager
def installed(load: float = 1.0, reading: float = 1.0) -> Iterator[None]:
    """memory_plant.installed with this plant: every simulate.run inside runs on one of its own that starts empty."""
    registered_run, registered_step = simulate.run, simulate.evaluate_step

    def run(*args, **kwargs) -> simulate.RunResult:
        if used := [name for name in mp.UNSUPPORTED if kwargs.get(name)]:
            raise ValueError(f"the request plant has no {', '.join(used)}")
        plant = mp.MemoryPlant.running = RequestPlant(load, int(kwargs.get("jitter_seed") or 0), reading)
        simulate.evaluate_step = plant.evaluate
        try:
            result = registered_run(*args, **{**kwargs, "plan_demand_transform": plant.seen})
        finally:
            simulate.evaluate_step, mp.MemoryPlant.running = registered_step, None
        return plant.scored(result)
    simulate.run = run
    try:
        yield
    finally:
        simulate.run = registered_run
