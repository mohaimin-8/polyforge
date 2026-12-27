"""A model server's batches, its queue and its neighbours: WP11c's primary form (programme 2).

llama.cpp decodes one batch after another. A batch holds one token of every answer under way and the whole
prompt of every request that has just got a slot (server.cpp, update_slots). So a long prompt holds up every
answer in its pod, and answers that are under way together share a batch's time:

    time of a batch = step(requests in service) + over its new prompts: prompt_fixed + per_prompt x tokens

for a pod that has the host to itself; every core that other pods keep busy changes the logarithm of its speed by
gamma. The step is measured for every number in service and need not lie on a line: the servers' kernels take rows
four at a time. The batch that reads a prompt also gives the first token of the answer, every later batch one more.

All else is as in queue_sim.simulate: Envoy's two random picks with replacement, first come, first served, `slots`
requests at a time, the gateway's cache in front, and a request that leaves after `timeout_s`. A server drops such a
request when the batch under way ends; one that was still waiting costs it nothing.

The costs come from the calibration's loops alone (batch_fit.py), a prompt's tokens from the server's own tokenizer
before the run (prompt_tokens.py), an answer's tokens from the calibration's answers.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Mapping, Sequence

import numpy as np

from queue_sim import HIT_S, SLOTS, TIMEOUT_S, Cache, NoCache


@dataclass(frozen=True)
class Costs:
    """One tier's pods, all alike: the seconds of a batch with 1, 2, ... answers under way, what each new prompt adds
    to them, and the cores a pod with work keeps busy."""
    steps_s: tuple[float, ...]
    per_prompt_s: float
    prompt_fixed_s: float
    cores: int

    def batch_s(self, in_service: int, prompts: Sequence[int]) -> float:
        reading = sum(max(0.0, self.prompt_fixed_s + self.per_prompt_s * n) for n in prompts)
        return self.steps_s[in_service - 1] + reading


@dataclass(frozen=True)
class Host:
    tiers: Mapping[str, Costs]
    gamma: float
    slots: int = SLOTS
    timeout_s: float = TIMEOUT_S
    hit_s: float = HIT_S


@dataclass(frozen=True)
class Ask:
    t: float                     # arrival, seconds
    tier: str
    prompt: int                  # tokens the server reads, its chat template's included
    answer: int                  # tokens it writes


class _Pod:
    def __init__(self, costs: Costs) -> None:
        self.costs = costs
        self.to_write: dict[int, int] = {}       # request in service -> tokens of its answer still to come
        self.waiting: deque[int] = deque()
        self.batch: tuple[int, ...] = ()         # the requests of the batch under way
        self.left_s = 0.0                        # what that batch still needs with the host to itself

    def __len__(self) -> int:
        return len(self.to_write) + len(self.waiting)

    def start_batch(self, asks: Sequence[Ask], slots: int) -> None:
        new = []
        while self.waiting and len(self.to_write) < slots:
            i = self.waiting.popleft()
            self.to_write[i] = asks[i].answer
            new.append(i)
        self.batch = tuple(self.to_write)
        self.left_s = self.costs.batch_s(len(self.batch), [asks[i].prompt for i in new]) if self.batch else 0.0

    def end_batch(self) -> list[int]:
        """One more token for every request of the batch that is still here. Returns those that are complete."""
        for i in self.batch:
            if i in self.to_write:
                self.to_write[i] -= 1
        done = [i for i, n in self.to_write.items() if n <= 0]
        for i in done:
            del self.to_write[i]
        return done

    def drop(self, i: int) -> None:
        if i in self.to_write:
            del self.to_write[i]
        else:
            self.waiting.remove(i)


class _Run:
    """The event loop of one run: arrivals, ends of batches and time-outs in order."""

    def __init__(self, asks: Sequence[Ask], pods: Mapping[str, int], host: Host, rng: np.random.Generator,
                 cache: Cache) -> None:
        self.asks, self.host, self.rng, self.cache = asks, host, rng, cache
        self.pods = {name: [_Pod(host.tiers[name]) for _ in range(n)] for name, n in pods.items()}
        self.all = [p for group in self.pods.values() for p in group]
        self.latency = [math.nan] * len(asks)
        self.hits = [False] * len(asks)
        self.home: dict[int, _Pod] = {}          # requests in the system, in order of arrival
        self.now = 0.0

    def working(self) -> list[tuple[_Pod, float]]:
        """The pods with a batch under way and their speed (1: the host to itself)."""
        busy = [p for p in self.all if p.batch]
        cores = sum(p.costs.cores for p in busy)
        return [(p, math.exp(self.host.gamma * (cores - p.costs.cores))) for p in busy]

    def next_timeout(self) -> tuple[float, int]:
        for i in self.home:                      # the earliest arrival still here
            return self.asks[i].t + self.host.timeout_s, i
        return math.inf, -1

    def advance(self, to: float, working: Sequence[tuple[_Pod, float]]) -> None:
        for p, v in working:
            p.left_s = max(0.0, p.left_s - (to - self.now) * v)
        self.now = to

    def pick(self, group: Sequence[_Pod]) -> _Pod:
        """Envoy's LEAST_REQUEST with two choices."""
        first, second = (group[int(self.rng.integers(len(group)))] for _ in range(2))
        return second if len(second) < len(first) else first

    def arrive(self, i: int) -> None:
        ask = self.asks[i]
        if self.cache.hit(i, ask.t):
            self.latency[i], self.hits[i] = self.host.hit_s, True
            return
        pod = self.pick(self.pods[ask.tier])
        self.home[i] = pod
        pod.waiting.append(i)
        if not pod.batch:
            pod.start_batch(self.asks, self.host.slots)

    def finish(self, pod: _Pod) -> None:
        for i in pod.end_batch():
            del self.home[i]
            self.latency[i] = self.now - self.asks[i].t
            self.cache.store(i, self.now)
        pod.start_batch(self.asks, self.host.slots)

    def run(self) -> tuple[list[float], list[bool]]:
        coming = deque(sorted(range(len(self.asks)), key=lambda i: self.asks[i].t))
        while coming or self.home:
            working = self.working()
            end, pod = min(((self.now + p.left_s / v, p) for p, v in working), key=lambda x: x[0],
                           default=(math.inf, None))
            out_at, out = self.next_timeout()
            due = self.asks[coming[0]].t if coming else math.inf
            if due < min(end, out_at):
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


def simulate(asks: Sequence[Ask], pods: Mapping[str, int], host: Host, rng: np.random.Generator,
             cache: Cache | None = None) -> tuple[list[float], list[bool]]:
    """(latency, cache hit) per request; the latency of one that timed out is infinite."""
    return _Run(asks, pods, host, rng, cache or NoCache()).run()
