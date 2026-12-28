"""Plant 2's mode B with memory: what a busy step leaves waiting is served in the steps after it (programme 2, H10).

The registered plant judges every 10 s step by itself. The testbed does not forget, and WP11c
(testbed/validation/PROTOCOL_V3.md) tests a model that does not either. This module puts the laws of its step form
under the simulator, for mode B's tenants, whose pools share no processor:

  - the admitted misses of a step arrive evenly over it and are served first come, first served;
  - a replica serves up to SLOTS of them at once, k together at k ** theta times the speed of one;
  - a request waits until there is a slot behind those before it, under the replicas then in force, and is served at
    the speed of the crowd it finds there, itself included;
  - a request that is not answered after TIMEOUT_S leaves.

L0 is the plant's single-stream latency of the tier and theta gives a full replica the plant's measured capacity, so
the two plants agree on a lone request and on a full replica. They differ in between, and in what a busy step leaves
behind.

A request is on time by the answer it really gets: a run is scored after its end, when every completion is known.
Every arm plans as before, on the registered model, from the step's demand and what is waiting (`seen`); none of
WP9's arms learns from the outcome of a step. Costs are the registered plant's. `scored` replaces what depends on
lateness in the scores (mean_violation, mean_jain, violation_step_share); the other latency figures of a run stay the
registered plant's and are not used.

    with memory_plant.installed(load=16):
        result = arms.execute("joint", params, run, "enforced")
"""

from __future__ import annotations

import dataclasses
import math
import sys
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, Mapping, Sequence

import numpy as np

JCAC = Path(__file__).resolve().parents[1] / "jcac_sim"
if str(JCAC) not in sys.path:
    sys.path.insert(0, str(JCAC))
import model  # noqa: E402
import simulate  # noqa: E402

SLOTS = 64              # the batch at which the plant's capacity was measured (calibration/tier_bench_batched.csv)
TIMEOUT_S = 120.0       # the testbed client's
DT_S = 0.5
STEP_S = model.CONTROL_INTERVAL_S
PER_STEP = round(STEP_S / DT_S)
SERVING = ("small", "mid", "large")
KIND = "chat"           # the population's workloads hold no other kind
EMPTY = 1e-9
UNSUPPORTED = ("transition_costs", "interference_injection", "chaos_planner_outage", "chaos_replica_kill")


@dataclass(frozen=True)
class Service:
    """How a replica serves on one tier."""

    l0_s: float
    theta: float

    def rate(self, inside: float, replicas: int) -> float:
        """Requests per second that a pool finishes with `inside` of them spread evenly over its replicas."""
        k = min(inside, SLOTS * replicas)
        return (k if k <= replicas else replicas * (k / replicas) ** self.theta) / self.l0_s

    def time_s(self, crowd: float) -> float:
        """A request's service time with `crowd` in service in its replica."""
        return self.l0_s * max(1.0, crowd) ** (1.0 - self.theta)


def services(load: float) -> dict[str, Service]:
    """Every tier's law from the plant now in force, whose capacity counts `load` real requests as one."""
    per_request = model.WORK_UNITS[KIND] * model.WU_AI_SCALE
    out = {}
    for tier in SERVING:
        l0 = model.tier_base_latency_ms(KIND, tier) / 1000.0
        full = load * model.REPLICA_CAPACITY_WU / (per_request * model.WU_TIER_FACTOR[tier])
        out[tier] = Service(l0, math.log(full * l0) / math.log(SLOTS))
    return out


@dataclass(frozen=True)
class Step:
    """What the score of one tenant-step needs beside the line itself."""

    offered: float          # real requests
    hits: float             # of them, answered on time from the cache
    target_s: float


@dataclass
class Line:
    """One tenant's requests, sub-step by sub-step."""

    came: list[float] = field(default_factory=lambda: [0.0])
    left: list[float] = field(default_factory=lambda: [0.0])
    replicas: list[int] = field(default_factory=list)
    tiers: list[str] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)

    @property
    def inside(self) -> float:
        return self.came[-1] - self.left[-1]

    @property
    def waiting(self) -> float:
        """Requests without a slot, under the replicas last in force."""
        return max(0.0, self.inside - SLOTS * self.replicas[-1]) if self.replicas else 0.0

    def move(self, new: float, replicas: int, tier: str, service: Service) -> None:
        out = min(self.inside + new, service.rate(self.inside, replicas) * DT_S)
        came, left = self.came[-1] + new, self.left[-1] + out
        late = len(self.came) - round(TIMEOUT_S / DT_S)
        if late > 0:                        # whoever came more than TIMEOUT_S ago has gone
            left = max(left, self.came[late])
        self.came.append(came)
        self.left.append(min(left, came))
        self.replicas.append(replicas)
        self.tiers.append(tier)


def entries(ahead: Sequence[float], left: Sequence[float], room: Sequence[float]) -> np.ndarray:
    """For the arrivals of every sub-step the first sub-step, from their own on, in which the `ahead` requests that
    came before them, less those that have left, fit into the slots (or the last one). Who comes later never enters
    earlier, so one pass over the sub-steps finds them all, also when the pool shrinks in between."""
    out, j = [], 0
    for s, before in enumerate(ahead):
        j = max(j, s)
        while j < len(room) - 1 and before - left[j] > room[j]:
            j += 1
        out.append(j)
    return np.array(out)


def on_time(target_s: np.ndarray, wait_s: np.ndarray, service_s: np.ndarray, sigma: float) -> np.ndarray:
    """The chance of each request to be answered within its target after its wait."""
    return np.array([model._lognormal_cdf(t - w, s, sigma) for t, w, s in zip(target_s, wait_s, service_s)])


class MemoryPlant:
    """The state of one run: a line per tenant."""

    running: "MemoryPlant | None" = None        # the plant of the run under way, for planners that look at its lines

    def __init__(self, load: float = 1.0) -> None:
        self.load, self.lines, self.plain = load, {}, {}
        self.services = services(load)
        self.sigma = model._lognormal_sigma(model.p95_factor(0.0))

    def evaluate(self, config: model.TenantConfig, state: model.TenantState, demand: model.Demand,
                 extra_ai_latency_ms: float = 0.0) -> model.StepMetrics:
        """model.evaluate_step's place in simulate.run: moves the tenant's line and returns the registered metrics."""
        if other := {k for k, rate in demand.rps.items() if rate > 0.0} - {KIND}:
            raise ValueError(f"the memory plant serves {KIND} requests only, not {sorted(other)}")
        line = self.lines.setdefault(config.tenant_id, Line())
        offered = demand.rps.get(KIND, 0.0) * STEP_S * self.load
        hit = model.hit_rate(state.cache_mb)
        target_s = model.SLO_BASE_MS["ai"] * model.SLO_CLASS_FACTOR[config.slo_class] / 1000.0
        line.steps.append(Step(offered, offered * hit, target_s))
        refused = state.tier == "none"
        tier = (line.tiers[-1] if line.tiers else "small") if refused else state.tier
        new = 0.0 if refused else offered * (1.0 - hit) / PER_STEP
        for _ in range(PER_STEP):
            line.move(new, state.replicas, tier, self.services[tier])
        return model.evaluate_step(config, state, demand, extra_ai_latency_ms)

    def seen(self, demands: Mapping[str, model.Demand]) -> dict[str, model.Demand]:
        """What every controller plans on: the step's demand and, as if it came again, what is waiting. The demand
        alone is kept in `plain`."""
        self.plain, out = demands, {}
        for tid, demand in demands.items():
            line = self.lines.get(tid)
            if line is None or line.waiting <= 0.0:
                out[tid] = demand
                continue
            missing = 1.0 - (line.steps[-1].hits / line.steps[-1].offered if line.steps[-1].offered > 0.0 else 0.0)
            again = line.waiting / (self.load * STEP_S * missing)
            out[tid] = model.Demand(rps={**demand.rps, KIND: demand.rps.get(KIND, 0.0) + again},
                                    crud_base_ms=demand.crud_base_ms)
        return out

    def late_shares(self, line: Line) -> np.ndarray:
        """Per step, the share of its requests not answered on time, by when each really got its slot."""
        while line.inside > EMPTY:                  # after the last step the pool stays as it is
            line.move(0.0, line.replicas[-1], line.tiers[-1], self.services[line.tiers[-1]])
        came, left = np.array(line.came), np.array(line.left)
        replicas = np.array(line.replicas)
        n = PER_STEP * len(line.steps)
        new, s = np.diff(came)[:n], np.arange(n)
        entry = entries((came[:n] + 0.5 * new).tolist(), line.left, (SLOTS * replicas).tolist())
        wait = np.where(entry > s, (entry - s - 0.5) * DT_S, 0.0)
        found = came[:-1] - left[:-1]
        crowd = np.minimum(found + 1.0, SLOTS * replicas)[entry] / replicas[entry]
        service = np.array([self.services[line.tiers[j]].time_s(k) for j, k in zip(entry, crowd)])
        target = np.repeat([x.target_s for x in line.steps], PER_STEP)
        within = (new * np.where(new > 0.0, on_time(target, wait, service, self.sigma), 0.0)).reshape(-1, PER_STEP)
        offered, hits = (np.array([getattr(x, f) for x in line.steps]) for f in ("offered", "hits"))
        with np.errstate(invalid="ignore", divide="ignore"):
            late = 1.0 - (hits + within.sum(axis=1)) / offered
        return np.where(offered > 0.0, np.clip(late, 0.0, 1.0), 0.0)

    def scored(self, result: simulate.RunResult) -> simulate.RunResult:
        """The run's result with every request judged by the answer it got."""
        late = np.array([self.late_shares(line) for line in self.lines.values()])
        jain = [model.jain_index(list(1.0 - step)) for step in late.T]
        return dataclasses.replace(result, mean_violation=float(late.mean()), mean_jain=float(np.mean(jain)),
                                   violation_step_share=float((late > 0.0).mean()))


@contextmanager
def installed(load: float = 1.0) -> Iterator[None]:
    """Every simulate.run inside runs on a memory plant of its own that starts empty. `load` real requests stand
    for one of the workload, as in the run's own model form, which divides the capacity by it."""
    registered_run, registered_step = simulate.run, simulate.evaluate_step

    def run(*args, **kwargs) -> simulate.RunResult:
        if used := [name for name in UNSUPPORTED if kwargs.get(name)]:
            raise ValueError(f"the memory plant has no {', '.join(used)}")
        plant = MemoryPlant.running = MemoryPlant(load)
        simulate.evaluate_step = plant.evaluate
        try:
            result = registered_run(*args, **{**kwargs, "plan_demand_transform": plant.seen})
        finally:
            simulate.evaluate_step, MemoryPlant.running = registered_step, None
        return plant.scored(result)
    simulate.run = run
    try:
        yield
    finally:
        simulate.run = registered_run
