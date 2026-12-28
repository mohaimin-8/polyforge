"""Search planners that differ in what they make of the requests that wait (programme 2, after H10).

H10 compares WP9's planners with ones whose model remembers (memory_planner.py). Those two differ in more than the
memory. The first forget at the end of every step, but they are told the queue: it is added to the step's demand as if
it came again, and their forecasters take it for demand. And they work out lateness by the registered model, while the
planners that remember have the plant's own law. So H10 does not say what a planner loses that is not told the queue at
all, as most of the published ones (research/LITERATURE_QUEUE.md, section 3), nor how much of the difference is the
memory and how much the law.

This module adds what is missing between the two. All have WP9's objective, moves, searches, budget and tuning ranges:

  arm            law          is told        a candidate is judged by
  joint_unseen   registered   nothing        the forecast of the demand, every step by itself
  joint          registered   the queue      a forecast made of demand and queue, every step by itself
  joint_once     registered   the queue      as joint_unseen, with the queue in the first step ahead as well
  joint_fresh    the plant's  nothing        as joint_unseen: every step by itself, from an empty line
  joint_ahead    the plant's  nothing        the steps ahead in one go, from an empty line: what one leaves, the next has
  joint_memory   the plant's  the queue      the steps ahead in one go, from the line as it stands

`joint` and `joint_memory` are H10's arms. `register` puts the four others beside them, and the same for the planners
that search knob by knob and one knob at a time.
"""

from __future__ import annotations

import dataclasses
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "comparators")]
import arms  # noqa: E402
import memory_plant  # noqa: E402
import model  # noqa: E402
from memory_plant import KIND  # noqa: E402
from memory_planner import DIGITS, RememberingPlanner  # noqa: E402
from tunable_planner import TruncatedForecast, TunablePlanner  # noqa: E402

SIGHTS = {"wp9_sight_planner": ("unseen", "once"), "wp9_law_planner": ("fresh", "ahead")}       # controller: its ways
BASES = ("joint", "per_knob", "one_knob")
ARMS = {f"{base}_{way}": base for base in BASES for ways in SIGHTS.values() for way in ways}
SAID = {"unseen": "not told what is waiting", "once": "what is waiting counts in the first step ahead",
        "fresh": "lateness by the laws of the plant with memory, every step by itself from an empty line",
        "ahead": "lateness by the laws of the plant with memory, the steps ahead in one go from an empty line"}


def _known(way: str, ways: Sequence[str]) -> str:
    if way not in ways:
        raise ValueError(f"this planner treats the queue in one of the ways {ways}, not {way!r}")
    return way


@dataclass
class BacklogForecast(TruncatedForecast):
    """A forecast of the demand, with what waits now in its first step."""

    waiting: float = 0.0        # as a rate: what would come in one step if the queue came again

    def horizon(self, risk_quantile: float | None = None) -> list[model.Demand]:
        first, *later = super().horizon(risk_quantile)
        rate = first.rps.get(KIND, 0.0) + self.waiting
        return [model.Demand(rps={**first.rps, KIND: rate}, crud_base_ms=first.crud_base_ms), *later]


class SightPlanner(TunablePlanner):
    """WP9's planner, which is not told the queue (`unseen`) or counts it in the first step ahead only (`once`)."""

    name = "wp9_sight_planner"

    def __init__(self, configs: dict, sight: str, **params) -> None:
        super().__init__(configs, **params)
        self.sight = _known(sight, SIGHTS[self.name])
        if memory_plant.MemoryPlant.running is None:
            raise RuntimeError("a planner that may be told the queue runs on a plant with memory only")
        self.plant = memory_plant.MemoryPlant.running
        if sight == "once":
            self.forecasts = {tid: BacklogForecast(method=f.method, steps=getattr(f, "steps", model.HORIZON_STEPS))
                              for tid, f in self.forecasts.items()}

    def plan(self, states: dict, demands: dict, *args, **kwargs) -> dict:
        """As WP9's, from the step's demand alone. `demands` holds the queue too (memory_plant.MemoryPlant.seen)."""
        plain = self.plant.plain
        if self.sight == "once":
            for tid, told in demands.items():
                self.forecasts[tid].waiting = told.rps.get(KIND, 0.0) - plain[tid].rps.get(KIND, 0.0)
        return super().plan(states, plain, *args, **kwargs)


@dataclass(frozen=True)
class WithoutLines:
    """A plant as somebody sees it who knows its laws and not its lines."""

    load: float
    services: Mapping[str, memory_plant.Service]
    sigma: float
    lines: Mapping[str, memory_plant.Line] = field(default_factory=dict)


class LawPlanner(RememberingPlanner):
    """H10's planner that remembers, with its law and without its memory: it does not see the line (`ahead`), and does
    not carry on what a step ahead leaves either (`fresh`)."""

    name = "wp9_law_planner"

    def __init__(self, configs: dict, sight: str, **params) -> None:
        super().__init__(configs, **params)
        self.sight = _known(sight, SIGHTS[self.name])
        self.blank = WithoutLines(self.lines_of.load, self.lines_of.services, self.lines_of.sigma)

    def _judge(self, tid: str, states: Sequence[model.TenantState], horizon: list) -> list[tuple[float, float, float]]:
        told, self.lines_of = self.lines_of, self.blank
        try:
            if self.sight == "ahead":
                return super()._judge(tid, states, horizon)
            each, judge = {}, super()._judge
            for d in horizon:           # a forecast that stays as it is is judged once
                if d.rps.get(KIND, 0.0) not in each:
                    each[d.rps.get(KIND, 0.0)] = judge(tid, states, [d])
            steps = [each[d.rps.get(KIND, 0.0)] for d in horizon]
        finally:
            self.lines_of = told
        return [tuple(round(sum(values) / len(steps), DIGITS) for values in zip(*of_state)) for of_state in zip(*steps)]


def register() -> None:
    """Put these planners beside WP9's arms, in this process."""
    for planner in (SightPlanner, LawPlanner):
        arms.FACTORIES[planner.name] = planner
        for name, base, way in ((f"{b}_{w}", b, w) for b in BASES for w in SIGHTS[planner.name]):
            published = arms.ARMS[base]
            arms.ARMS[name] = dataclasses.replace(
                published, name=name, controller=planner.name, fixed=(*published.fixed, ("sight", way)),
                maps_to=f"{base} with queue_sight.{planner.__name__}",
                description=f"{published.description}; {SAID[way]}")
