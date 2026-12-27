"""Search planners whose model remembers (programme 2, H10).

WP9's planners judge a candidate by the registered model, which forgets at the end of every 10 s step what is still
waiting. On the plant with memory (memory_plant.py) that model is wrong, so a loss of joint search there can come from
its model and not from the search. The planners of this module separate the two. They are WP9's in everything but one
thing: how late a candidate's requests would be is worked out by the plant's own laws, from the tenant's line as it
stands and with the candidate in force over the whole forecast (`outlook`). Objective, forecasters, moves, searches,
budget and tuning ranges are unchanged. What their model does not know is the demand to come and the moves they will
make later.

They are told the step's demand and the line itself, both of which a serving stack reports, and not, as WP9's are, the
waiting requests as if they came again.

Their model is the plant's own, which no operator has. So each comes once more with a belief that is wrong: it takes
the servers to be 0.5 to 2 times as fast as they are (`believed`), and sees the line as it really is.

Inside `logged` the decisions go through the interaction index (research/theory/controller_index.py), as those of
WP9's joint planner do: how much the knobs interact is a property of the model that the planner looks through.

`register` puts them beside WP9's arms as joint_memory, per_knob_memory and one_knob_memory, and joint_memory@0.75 is
the first with servers believed 0.75 times as fast.
"""

from __future__ import annotations

import dataclasses
import math
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from statistics import NormalDist
from typing import Iterator, Mapping, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "comparators"), str(HERE.parent / "theory")]
import arms  # noqa: E402
import memory_plant  # noqa: E402
import model  # noqa: E402
from controller_index import analyse_plan  # noqa: E402
from memory_plant import DT_S, KIND, PER_STEP, SERVING, SLOTS, STEP_S, TIMEOUT_S  # noqa: E402
from tunable_planner import TunablePlanner  # noqa: E402

CONTROLLER = "wp9_memory_planner"
ARMS = {f"{base}_memory": base for base in ("joint", "per_knob", "one_knob")}
BELIEFS = (0.5, 0.75, 1.25, 1.5, 2.0)       # how fast the servers are taken to be, in times of what they are
UNSUPPORTED = ("belief_scale", "headroom_calibration", "quality_weight")
DIGITS = 10                 # what a candidate is worth is rounded, so that no plan hangs on a processor's last bit
_Z = np.linspace(-8.0, 8.0, 16001)
_BELOW = np.array([0.5 * (1.0 + math.erf(z / math.sqrt(2.0))) for z in _Z])


@dataclass(frozen=True)
class Outlook:
    """What a plant would make of the steps ahead: a row per step, a column per candidate."""

    late: np.ndarray            # the share of a step's requests that are not answered on time
    p95_s: np.ndarray           # the 95th percentile of their latency


@dataclass(frozen=True)
class Pools:
    """The candidates' pools, one per column."""

    replicas: np.ndarray
    l0_s: np.ndarray
    theta: np.ndarray

    @property
    def room(self) -> np.ndarray:
        return SLOTS * self.replicas

    def rate(self, inside: np.ndarray) -> np.ndarray:
        """memory_plant.Service.rate for every column."""
        k = np.minimum(inside, self.room)
        return np.where(k <= self.replicas, k, self.replicas ** (1.0 - self.theta) * k ** self.theta) / self.l0_s


def believing(arm: str, speed: float) -> str:
    """The name of the arm whose planner takes the servers to be `speed` times as fast as they are."""
    return f"{arm}@{speed:g}"


def believed(services: Mapping[str, memory_plant.Service], speed: float) -> dict[str, memory_plant.Service]:
    """The servers' laws if every one of them were `speed` times as fast."""
    if not speed > 0.0:
        raise ValueError(f"servers cannot be {speed} times as fast")
    return {tier: dataclasses.replace(law, l0_s=law.l0_s / speed) for tier, law in services.items()}


def pools_of(states: Sequence[model.TenantState], services: Mapping[str, memory_plant.Service]) -> Pools:
    laws = [services[s.tier] for s in states]
    return Pools(np.array([float(s.replicas) for s in states]), np.array([x.l0_s for x in laws]),
                 np.array([x.theta for x in laws]))


def timed_out(line: memory_plant.Line, n: int) -> np.ndarray:
    """Of the requests now in the line, how many have given up by the end of each of the next `n` sub-steps."""
    first = len(line.came) - round(TIMEOUT_S / DT_S)
    return np.array([line.came[i] - line.left[-1] if i > 0 else 0.0 for i in range(first, first + n)])


def departures(came: np.ndarray, new: np.ndarray, gone: np.ndarray, pools: Pools) -> np.ndarray:
    """memory_plant.Line.move, sub-step by sub-step for all columns at once: how many have left by the start of each."""
    left = np.zeros_like(came)
    for s in range(len(new)):
        inside = came[s] - left[s]
        out = np.minimum(inside + new[s], pools.rate(inside) * DT_S)
        left[s + 1] = np.minimum(np.maximum(left[s] + out, gone[s]), came[s + 1])
    return left


def entries(came: np.ndarray, new: np.ndarray, left: np.ndarray, pools: Pools) -> tuple[np.ndarray, np.ndarray]:
    """The sub-step in which the arrivals of each sub-step get their slot (memory_plant.entries), and how many they
    find in the pool then. Behind the last sub-step nobody comes any more, and the pool goes on at its full rate for as
    long as anybody waits for a slot."""
    n, own = len(new), np.arange(len(new))
    full, inside = pools.rate(pools.room) * DT_S, came - left
    entry, found = np.empty(new.shape, dtype=int), np.empty(new.shape)
    for c, room in enumerate(pools.room):
        need = came[:n, c] + 0.5 * new[:, c] - room             # so many must have left before
        at = np.searchsorted(left[:, c], need)
        after = at > n
        at[after] = n + np.ceil((need[after] - left[n, c]) / full[c])
        entry[:, c] = np.maximum(at, own)
        found[:, c] = inside[np.minimum(entry[:, c], n), c] - np.maximum(at - n, 0) * full[c]
    return entry, found


def on_time(target_s: float, wait_s: np.ndarray, service_s: np.ndarray, sigma: float) -> np.ndarray:
    """memory_plant.on_time for arrays."""
    rest = target_s - wait_s
    z = (np.log(np.maximum(rest, 1e-300)) - np.log(service_s) + 0.5 * sigma * sigma) / sigma
    return np.where(rest > 0.0, np.interp(z, _Z, _BELOW), 0.0)


def tail_factor(hit: float, sigma: float) -> float:
    """The 95th percentile of all requests over the mean service time of a miss, if every hit is faster than that; 0
    if the hits alone reach the percentile."""
    level = 1.0 - 0.05 / (1.0 - hit) if hit < 0.95 else 0.0
    return math.exp(NormalDist().inv_cdf(level) * sigma - 0.5 * sigma * sigma) if level > 0.0 else 0.0


def outlook(plant: memory_plant.MemoryPlant, tenant: str, states: Sequence[model.TenantState],
            offered: Sequence[float], target_s: float,
            services: Mapping[str, memory_plant.Service] | None = None) -> Outlook:
    """The steps ahead if `offered` requests come in them and one of the `states`, which all serve, is held; served
    by the plant's laws, or by those that somebody believes in."""
    line = plant.lines.get(tenant) or memory_plant.Line()
    n, pools = PER_STEP * len(offered), pools_of(states, services or plant.services)
    hit = np.array([model.hit_rate(s.cache_mb) for s in states])
    new = np.repeat(np.outer(np.asarray(offered, dtype=float) / PER_STEP, 1.0 - hit), PER_STEP, axis=0)
    came = line.inside + np.vstack([np.zeros(len(states)), np.cumsum(new, axis=0)])
    left = departures(came, new, timed_out(line, n), pools)
    entry, found = entries(came, new, left, pools)
    own = np.arange(n)[:, None]
    wait = np.where(entry > own, (entry - own - 0.5) * DT_S, 0.0)
    crowd = np.minimum(found + 1.0, pools.room) / pools.replicas
    service = pools.l0_s * np.maximum(1.0, crowd) ** (1.0 - pools.theta)

    def per_step(x: np.ndarray) -> np.ndarray:
        return x.reshape(len(offered), PER_STEP, len(states)).mean(axis=1)
    late = (1.0 - hit) * (1.0 - per_step(on_time(target_s, wait, service, plant.sigma)))
    tail = np.array([tail_factor(h, plant.sigma) for h in hit])
    p95 = np.where(tail > 0.0, per_step(wait) + per_step(service) * tail, model.CACHE_HIT_LATENCY_MS / 1000.0)
    come = np.asarray(offered, dtype=float)[:, None] > 0.0
    return Outlook(np.where(come, late, 0.0), np.where(come, p95, 0.0))


class RememberingPlanner(TunablePlanner):
    """WP9's planner with the plant's own memory in its model."""

    name = CONTROLLER
    log: list[dict] | None = None               # `logged` puts a list here for a run whose decisions are wanted

    def __init__(self, configs: dict, believed_speed: float = 1.0, **params) -> None:
        super().__init__(configs, **params)
        if used := [name for name in UNSUPPORTED if getattr(self, name, None)]:
            raise ValueError(f"the planner that remembers has no {', '.join(used)}")
        if memory_plant.MemoryPlant.running is None:
            raise RuntimeError("a planner that remembers runs on the plant with memory only")
        self.lines_of = memory_plant.MemoryPlant.running
        self.laws = believed(self.lines_of.services, believed_speed)

    def plan(self, states: dict, demands: dict, *args, **kwargs) -> dict:
        self._held = states
        plans = super().plan(states, self.lines_of.plain, *args, **kwargs)
        if RememberingPlanner.log is not None:
            RememberingPlanner.log.extend(analyse_plan(self))
        return plans

    def _project(self, tid: str, state: model.TenantState, horizon: list, tag: int = 0) -> tuple[float, float, float]:
        """As the published one; whatever can be asked about the tenant in this cycle is worked out at once."""
        if (tid, state, tag) not in self._project_memo:
            batch = list(dict.fromkeys((state, *self._lattice(tid, self._held[tid]))))
            self._project_memo.update({(tid, s, tag): x for s, x in zip(batch, self._judge(tid, batch, horizon))})
        return self._project_memo[tid, state, tag]

    def _judge(self, tid: str, states: Sequence[model.TenantState], horizon: list) -> list[tuple[float, float, float]]:
        """Per state its mean cost, late share and objective over the forecast. The cost is the registered model's,
        and so is everything about a state that refuses its requests."""
        config, demands = self.configs[tid], [self._planning_demand(tid, d) for d in horizon]
        target_s = model.SLO_BASE_MS["ai"] * model.SLO_CLASS_FACTOR[config.slo_class] / 1000.0
        offered = [d.rps.get(KIND, 0.0) * STEP_S * self.lines_of.load for d in demands]
        serving = [s for s in states if s.tier in SERVING]
        ahead = outlook(self.lines_of, tid, serving, offered, target_s, self.laws)
        over = np.maximum(0.0, ahead.p95_s / target_s - 1.0)
        column = {s: i for i, s in enumerate(serving)}
        out = []
        for s in states:
            steps = [model.evaluate_step(config, s, d) for d in demands]
            late, excess = ((ahead.late[:, column[s]], over[:, column[s]]) if s in column else
                            (np.array([m.violation for m in steps]), np.array([m.excess for m in steps])))
            shape = late if self.objective_term == "violation" else np.log1p(excess)
            out.append((sum(m.cost_usd for m in steps) / len(steps), round(float(late.mean()), DIGITS),
                        round(float(shape.mean()), DIGITS)))
        return out


@contextmanager
def logged() -> Iterator[list[dict]]:
    """The analysed decisions of the planners that remember, inside the block and in this process."""
    RememberingPlanner.log = log = []
    try:
        yield log
    finally:
        RememberingPlanner.log = None


def register() -> None:
    """Put the planners that remember beside WP9's arms, in this process."""
    arms.FACTORIES[CONTROLLER] = RememberingPlanner
    for name, base in ARMS.items():
        published = arms.ARMS[base]
        ours = dataclasses.replace(
            published, name=name, controller=CONTROLLER, maps_to=f"{base} with memory_planner.RememberingPlanner",
            description=f"{published.description}; lateness by the laws of the plant with memory")
        arms.ARMS[name] = ours
        for speed in BELIEFS:
            mistaken = believing(name, speed)
            arms.ARMS[mistaken] = dataclasses.replace(
                ours, name=mistaken, fixed=(*ours.fixed, ("believed_speed", speed)),
                description=f"{ours.description}, the servers taken to be {speed:g} times as fast as they are")
