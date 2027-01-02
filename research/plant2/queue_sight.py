"""Search planners that differ in their law and in what they see of the requests that wait (programme 2, after H10).

H10 compares WP9's planners with ones whose model remembers (memory_planner.py). Those two differ in more than the
memory. The first forget at the end of every step, but they are told the queue: it is added to the step's demand as if
it came again. And they work out lateness by the registered model, while the planners that remember have the plant's own
law. So H10 does not say what a planner loses that is not told the queue at all, as most of the published ones
(research/LITERATURE_QUEUE.md, section 3), nor how much of the difference is the memory and how much the law. And none
of them could plan for more or less than the demand it expects, which H11's live planners could: there the sight of the
queue was worth nothing that could be measured (testbed/h11/main/H11.md).

This module has the five planners that take these apart. All have WP9's objective, moves, searches, budget and tuning
ranges, and one range more, the same for all: a `headroom`, the times the expected demand for which a candidate's
lateness is worked out. Its money is that of the expected demand itself.

  arm            law          is told      a candidate is judged by
  joint_unseen   registered   nothing      the forecast of the demand, every step by itself
  joint_told     registered   the queue    a forecast made of demand and queue, every step by itself
  joint_fresh    the plant's  nothing      the forecast of the demand, every step by itself and from an empty line
  joint_ahead    the plant's  nothing      the steps ahead in one go, from an empty line: what one leaves, the next has
  joint_sees     the plant's  the queue    the steps ahead in one go, from the line as it stands

With a headroom of 1, `joint_told` is H10's `joint` and `joint_sees` its `joint_memory`, bit for bit. `register` puts
the five beside WP9's arms.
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
from tunable_planner import TunablePlanner  # noqa: E402

BASE = "joint"
SIGHTS = {"wp9_sight_planner": ("unseen", "told"), "wp9_law_planner": ("fresh", "ahead", "sees")}   # controller: ways
ARMS = tuple(f"{BASE}_{way}" for ways in SIGHTS.values() for way in ways)
SAID = {"unseen": "not told what is waiting", "told": "told what is waiting as if it came again",
        "fresh": "lateness by the laws of the plant with memory, every step by itself from an empty line",
        "ahead": "lateness by the laws of the plant with memory, the steps ahead in one go from an empty line",
        "sees": "lateness by the laws of the plant with memory, the steps ahead in one go from the line as it stands"}
HEADROOM = arms.Param("headroom", "float", 1.0, 0.7, 4.0, log=True,
                      doc="times the expected demand for which a candidate's lateness is worked out")
MARGIN = 16                 # added to a projection's tag when it is made for the demand with its headroom

Judged = tuple[float, float, float]         # a candidate's mean cost, late share and objective over the forecast


def _known(way: str, ways: Sequence[str]) -> str:
    if way not in ways:
        raise ValueError(f"this planner treats the queue in one of the ways {ways}, not {way!r}")
    return way


def _positive(headroom: float) -> float:
    if not headroom > 0.0:
        raise ValueError(f"a headroom of {headroom} leaves no demand")
    return float(headroom)


def times(horizon: Sequence[model.Demand], factor: float) -> list[model.Demand]:
    """The same forecast with `factor` times the requests."""
    return [model.Demand(rps={k: factor * v for k, v in d.rps.items()}, crud_base_ms=d.crud_base_ms) for d in horizon]


class SightPlanner(TunablePlanner):
    """WP9's planner with a headroom, which is told the queue as H10's is (`told`) or is not (`unseen`)."""

    name = "wp9_sight_planner"

    def __init__(self, configs: dict, sight: str, headroom: float = 1.0, **params) -> None:
        super().__init__(configs, **params)
        self.sight, self.headroom = _known(sight, SIGHTS[self.name]), _positive(headroom)
        if memory_plant.MemoryPlant.running is None:
            raise RuntimeError("a planner that may be told the queue runs on a plant with memory only")
        self.plant = memory_plant.MemoryPlant.running

    def plan(self, states: dict, demands: dict, *args, **kwargs) -> dict:
        """As WP9's. `demands` holds the queue too (memory_plant.MemoryPlant.seen), `plain` the step's demand alone."""
        return super().plan(states, demands if self.sight == "told" else self.plant.plain, *args, **kwargs)

    def _project(self, tid: str, state: model.TenantState, horizon: list, tag: int = 0) -> Judged:
        cost, late, shape = super()._project(tid, state, horizon, tag)
        if self.headroom != 1.0:
            if (tid, state, tag + MARGIN) not in self._project_memo:
                super()._project(tid, state, times(horizon, self.headroom), tag + MARGIN)
            _, late, shape = self._project_memo[tid, state, tag + MARGIN]
        return cost, late, shape


@dataclass(frozen=True)
class WithoutLines:
    """A plant as somebody sees it who knows its laws and not its lines."""

    load: float
    services: Mapping[str, memory_plant.Service]
    sigma: float
    lines: Mapping[str, memory_plant.Line] = field(default_factory=dict)


class LawPlanner(RememberingPlanner):
    """H10's planner that remembers, with a headroom (`sees`); without the sight of the line (`ahead`); and without
    carrying on what a step ahead leaves either (`fresh`)."""

    name = "wp9_law_planner"

    def __init__(self, configs: dict, sight: str, headroom: float = 1.0, **params) -> None:
        super().__init__(configs, **params)
        self.sight, self.headroom = _known(sight, SIGHTS[self.name]), _positive(headroom)
        self.blank = WithoutLines(self.lines_of.load, self.lines_of.services, self.lines_of.sigma)

    def _judge(self, tid: str, states: Sequence[model.TenantState], horizon: list) -> list[Judged]:
        if self.headroom == 1.0:
            return self._late(tid, states, horizon)
        late = self._late(tid, states, times(horizon, self.headroom))
        return [(self._money(tid, s, horizon), *of_state[1:]) for s, of_state in zip(states, late)]

    def _money(self, tid: str, state: model.TenantState, horizon: list) -> float:
        demands = [self._planning_demand(tid, d) for d in horizon]
        return sum(model.evaluate_step(self.configs[tid], state, d).cost_usd for d in demands) / len(demands)

    def _late(self, tid: str, states: Sequence[model.TenantState], horizon: list) -> list[Judged]:
        if self.sight == "sees":
            return super()._judge(tid, states, horizon)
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
    published = arms.ARMS[BASE]
    for planner in (SightPlanner, LawPlanner):
        arms.FACTORIES[planner.name] = planner
        for way in SIGHTS[planner.name]:
            name = f"{BASE}_{way}"
            arms.ARMS[name] = dataclasses.replace(
                published, name=name, controller=planner.name, fixed=(*published.fixed, ("sight", way)),
                space=(*published.space, HEADROOM), maps_to=f"{BASE} with queue_sight.{planner.__name__}",
                description=f"{published.description}; {SAID[way]}; with a headroom")
