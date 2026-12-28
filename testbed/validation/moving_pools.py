"""The queue model of WP11c while a planner moves the pools (programme 2, exploratory).

WP11c tested `batch_sim` on cells whose pods never change. Here the same model, with its laws and constants untouched,
follows the changes that the actuator wrote down during a run (testbed/actuator/): pods that come, pods that go, and a
cache whose budget moves. What a change does is read from the testbed's configuration and fitted to nothing:

  a new pod     gets requests once it is Ready and the proxy knows it. Envoy asks the DNS every second, and an answer
                may be up to 5 s old (testbed/k8s/base/envoy.yaml, testbed/k8s/mode-b/llama.yaml);
  a lost pod    is the youngest of its tier, as Kubernetes chooses. It gets requests for as long as the proxy knows
                it, and serves what it has for the 20 s that its preStop hook keeps it. What is left then breaks;
  the cache     has its new budget from the moment the knob was set, and evicts what no longer fits.

Not modelled: the processor time that a pod takes to load its model.
"""

from __future__ import annotations

import json
import math
import statistics
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Protocol, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import batch_sim as bs  # noqa: E402

PRE_STOP_S = 20.0


@dataclass(frozen=True)
class Delays:
    """How long the proxy may take to learn of a pod: its own question's turn, and the age of the DNS's answer."""
    refresh_s: float = 1.0
    ttl_s: float = 5.0

    def draw(self, rng: np.random.Generator) -> float:
        return float(rng.uniform(0.0, self.refresh_s) + rng.uniform(0.0, self.ttl_s))


@dataclass(frozen=True)
class Change:
    t: float                     # seconds after the load's start
    tier: str
    pods: int                    # what the tier was set to
    ready: float | None          # of a growing tier: when its new pods were Ready


@dataclass(frozen=True)
class Budget:
    t: float
    tenant: str
    mb: int


@dataclass(frozen=True)
class PodLife:
    tier: str
    ready: float
    gone: float                  # when it was taken away


@dataclass(frozen=True)
class Outcome:
    latency: list[float]         # infinite: timed out or broken
    hits: list[bool]
    broken: int


class MovingBudget(bs.Cache, Protocol):
    def set_budget(self, tenant: str, mb: int, now: float) -> None: ...


def pods_over_time(first: Mapping[str, int], changes: Sequence[Change]) -> list[PodLife]:
    """Every pod of a run. A shrinking tier loses its youngest."""
    out = []
    for tier, n in first.items():
        alive, lost = [PodLife(tier, -math.inf, math.inf)] * n, []
        for c in sorted((c for c in changes if c.tier == tier), key=lambda c: c.t):
            grown = [PodLife(tier, c.t if c.ready is None else c.ready, math.inf)] * max(0, c.pods - len(alive))
            lost += [PodLife(tier, p.ready, c.t) for p in alive[c.pods:]]
            alive = [*alive[:c.pods], *grown]
        out += [*alive, *lost]
    return out


class _Moving(bs._Run):
    """batch_sim's event loop with changes in between."""

    def __init__(self, asks: Sequence[bs.Ask], lives: Sequence[PodLife], host: bs.Host, rng: np.random.Generator,
                 cache: MovingBudget | bs.NoCache, budgets: Sequence[Budget], delays: Delays) -> None:
        tiers = dict.fromkeys(p.tier for p in lives)
        super().__init__(asks, {t: 0 for t in tiers}, host, rng, cache)
        self.broken = 0
        chance, changes = rng.spawn(1)[0], []            # the delays take nothing from the model's own draws
        for life in lives:
            pod = bs._Pod(host.tiers[life.tier])
            changes += self.life_of(life, pod, delays, chance)
        changes += [(b.t, lambda b=b: cache.set_budget(b.tenant, b.mb, self.now)) for b in budgets]
        self.changes: deque[tuple[float, Callable[[], None]]] = deque(sorted(changes, key=lambda x: x[0]))

    def life_of(self, life: PodLife, pod: bs._Pod, delays: Delays,
                chance: np.random.Generator) -> list[tuple[float, Callable[[], None]]]:
        known, group = life.ready, self.pods[life.tier]
        if math.isfinite(known):
            known += delays.draw(chance)
        if math.isinf(life.gone):
            return [(known, lambda: self.join(pod, group))]
        forgotten = life.gone + delays.draw(chance)
        if known >= forgotten:
            return []                                    # gone before the proxy had seen it
        return [(known, lambda: self.join(pod, group)), (forgotten, lambda: group.remove(pod)),
                (life.gone + PRE_STOP_S, lambda: self.stop(pod))]

    def join(self, pod: bs._Pod, group: list[bs._Pod]) -> None:
        group.append(pod)
        self.all.append(pod)

    def stop(self, pod: bs._Pod) -> None:
        for i in [*pod.to_write, *pod.waiting]:
            del self.home[i]
            self.latency[i] = math.inf
            self.broken += 1
        self.all.remove(pod)

    def run(self) -> tuple[list[float], list[bool]]:
        coming = deque(sorted(range(len(self.asks)), key=lambda i: self.asks[i].t))
        while coming or self.home:
            working = self.working()
            end, pod = min(((self.now + p.left_s / v, p) for p, v in working), key=lambda x: x[0],
                           default=(math.inf, None))
            out_at, out = self.next_timeout()
            due = self.asks[coming[0]].t if coming else math.inf
            if self.changes and self.changes[0][0] <= min(due, end, out_at):
                at, change = self.changes.popleft()
                self.advance(max(at, self.now), working)
                change()
            elif due < min(end, out_at):
                self.advance(due, working)
                self.arrive(coming.popleft())
            elif end <= out_at:
                self.advance(end, working)
                self.finish(pod)
            else:
                self.advance(out_at, working)
                self.home.pop(out).drop(out)
                self.latency[out] = math.inf
        return self.latency, self.hits


def simulate(asks: Sequence[bs.Ask], lives: Sequence[PodLife], host: bs.Host, rng: np.random.Generator,
             cache: MovingBudget | None = None, budgets: Sequence[Budget] = (), delays: Delays = Delays()) -> Outcome:
    moving = _Moving(asks, lives, host, rng, cache or bs.NoCache(), budgets, delays)
    latency, hits = moving.run()
    return Outcome(latency, hits, moving.broken)


def ready_at(records: Sequence[Mapping], step: int, tier: str, t: float, start_unix: float,
             startups: Sequence[float]) -> float:
    """When a tier's new pods were Ready. If the actuator had to go on before it saw them, they are given the mean of
    the start-up times, of all runs, that are longer than it had waited."""
    for r in records:
        if r.get("step") == step and r.get("tier") == tier:
            if r["event"] == "ready":
                return r["ready_unix"] - start_unix
            if r["event"] == "not_ready":
                longer = [s for s in startups if s > r["waited_s"]]
                return t + (statistics.fmean(longer) if longer else r["waited_s"])
    raise ValueError(f"step {step}: the log does not say what became of the new pods of {tier}")


def read_changes(text: str, start_unix: float,
                 startups: Sequence[float]) -> tuple[dict[str, int], list[Change], list[Budget]]:
    """The pools at the load's start, the changes after it and the cache's budgets, from the actuator's log."""
    records = [json.loads(line) for line in text.splitlines() if line.strip()]
    first: dict[str, int] = {}
    changes, budgets = [], []
    for r in (r for r in records if r["event"] == "decision"):
        t = r["applied_unix"] - start_unix
        budgets += [Budget(t, tenant, k["cache_size_mb"]) for tenant, k in r["knobs"].items()]
        if t < 0:
            first = {**first, **r.get("applied", {})}
            continue
        for tier, n in r.get("applied", {}).items():
            if n != r["previous"][tier]:
                grows = n > r["previous"][tier]
                changes.append(Change(t, tier, n, ready_at(records, r["step"], tier, t, start_unix, startups)
                                      if grows else None))
    return dict(sorted(first.items(), reverse=True)), changes, budgets
