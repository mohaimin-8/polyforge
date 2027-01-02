"""The plants of H10 and H12 on the cells of the GPU test (programme 2). Made after that test's score; it decides
nothing.

The GPU test gave its forms the speed that a session's loops had measured at every number of requests in service. The
campaigns' plants do not have that. They know how long a lone request takes and how many requests a full replica
answers, and join the two by a power law. So the test's verdict on `steps` does not reach their law. Here the plants'
own programs serve the test's cells, with these two numbers and the spread of the sizes from the same loops:

  H10   research/plant2/memory_plant.py: a step's requests come evenly over it and are served as one stream
  H12   research/plant2/request_plant.py, the plant of H10's check as well: every request by itself

They meet the same requests as the test's forms and are held against the same measured attainments.

    python plants_on_cards.py --runs ../gpu/runs --cells ../gpu/cells.json --out PLANTS.md
"""

from __future__ import annotations

import argparse
import math
import statistics
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Iterator, Mapping, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(HERE), *(str(REPO / p) for p in ("testbed/gpu", "testbed/validation", "research/plant2",
                                                     "research/jcac_sim"))]
import batch_fit  # noqa: E402
import cells_recount as again  # noqa: E402
import gpu_fit  # noqa: E402
import gpu_predict  # noqa: E402
import memory_plant as mp  # noqa: E402
import request_plant as rp  # noqa: E402

TIER = "card"
SEED = 20270102
FORMS = {"H10": "H10's plant", "H12": "the plant of H12 and of H10's check",
         "steps": "the test's form on counts, with the measured speeds",
         "batches": "the test's form for every request, with the measured speeds"}


@dataclass(frozen=True)
class Pool:
    law: mp.Service
    sigma: float                # the spread of the sizes' logarithms
    replicas: int


@dataclass(frozen=True)
class Requests:
    at: np.ndarray              # seconds, in order
    size: np.ndarray            # the time that each takes alone, over the mean of the whole data set

    def per_step(self, steps: int) -> np.ndarray:
        return np.bincount((self.at // mp.STEP_S).astype(int), minlength=steps)


Serve = Callable[[Requests, Pool, float, int], np.ndarray]      # per step, how many of its requests are on time


def law_of(lone_s: float, full_rps: float) -> mp.Service:
    """The plants' law (`memory_plant.services`) through a lone request and a full replica."""
    return mp.Service(lone_s, math.log(full_rps * lone_s) / math.log(mp.SLOTS))


class OnePool(mp.MemoryPlant):
    """H10's plant with one pool of the cards in place of the registered tiers."""

    def __init__(self, pool: Pool) -> None:
        self.load, self.lines, self.plain = 1.0, {}, {}
        self.services, self.sigma = {TIER: pool.law}, pool.sigma


def by_h10s_plant(requests: Requests, pool: Pool, target_s: float, steps: int) -> np.ndarray:
    line, came = mp.Line(), requests.per_step(steps)
    for n in came:
        line.steps.append(mp.Step(float(n), 0.0, target_s))
        for _ in range(mp.PER_STEP):
            line.move(n / mp.PER_STEP, pool.replicas, TIER, pool.law)
    return came * (1.0 - OnePool(pool).late_shares(line))


def by_h12s_plant(requests: Requests, pool: Pool, target_s: float, steps: int) -> np.ndarray:
    """The mean over as many runs as the test's own form had where the client has a choice between two replicas."""
    step_of, runs = (requests.at // mp.STEP_S).astype(int), gpu_predict.REPLICATIONS if pool.replicas > 1 else 1
    out = np.zeros(steps)
    for run in range(runs):
        picks = np.random.default_rng([SEED, run]).uniform(size=(len(requests.at), 2))
        each, line = np.column_stack([requests.at, requests.size, picks]), rp.RequestLine({TIER: pool.law})
        for k in range(steps):
            line.targets.append(target_s)
            line.step(list(map(tuple, each[step_of == k].tolist())), pool.replicas, TIER, (k + 1.0) * mp.STEP_S)
        line.finish_all()
        out += line.on_time() / runs
    return out


PLANTS: dict[str, Serve] = {"H10": by_h10s_plant, "H12": by_h12s_plant}


def attainment(within: np.ndarray, came: np.ndarray, warm_up_steps: int) -> float:
    return float(within[warm_up_steps:].sum() / came[warm_up_steps:].sum())


def of_session(cell: Mapping, session: int, runs: Path) -> tuple[Requests, Pool, Mapping]:
    """The cell's requests, and its pool as the session's loops found it: for a plant, and as the test knew it."""
    own = runs / f"session{session}" / cell["tier"]
    asks = gpu_predict.asks_of(cell, own, gpu_fit.read_lengths(own.parent / "lengths.csv.gz"))
    known = again.read_json(own / "parameters.json")["pools"][str(cell["replicas"])]
    alone = np.array([batch_fit.mean_request_s(known["costs"], a.prompt, a.answer) for a in asks])
    pool = Pool(law_of(known["l0_s"], known["capacity_rps"]), known["sigma"], cell["replicas"])
    return Requests(np.array([a.t for a in asks]), alone / known["l0_s"]), pool, known


def predicted(cell: Mapping, session: int, runs: Path, design: Mapping) -> dict[str, float]:
    requests, pool, _ = of_session(cell, session, runs)
    steps, warm_up = (round(design[x] / mp.STEP_S) for x in ("duration_s", "warmup_s"))
    return {name: attainment(serve(requests, pool, design["slo_s"], steps), requests.per_step(steps), warm_up)
            for name, serve in PLANTS.items()}


def with_the_plants(test: again.Test, design: Mapping, runs: Path) -> again.Test:
    """The test's cells with what the plants say of them, a mean over the same sessions as the test's forms."""
    cells = {}
    for c in design["cells"]:
        counted = [s for s in range(len(design["sessions"])) if f"cell {c['cell']} in session {s}" not in test.left_out]
        said, old = [predicted(c, s, runs, design) for s in counted], test.cells[c["cell"]]
        cells[c["cell"]] = again.Cell(old.measured, {**old.predicted, **{
            name: statistics.fmean(x[name] for x in said) for name in PLANTS}})
    return replace(test, forms=tuple(FORMS), cells=cells)


def speeds(design: Mapping, runs: Path) -> Iterator[tuple[int, list[float], list[float]]]:
    """Per number in service, how many times as fast as with a lone request every pool worked, and by the power law."""
    pools = {(s, c["tier"], c["replicas"]): of_session(c, s, runs)[1:]
             for s in range(len(design["sessions"])) for c in design["cells"]}
    for k in (1, 2, 4, 8, 16, 32, 64):
        yield k, [known["speeds"][k] for _, known in pools.values()], [k ** p.law.theta for p, _ in pools.values()]


def apart(test: again.Test, form: str) -> list[float]:
    return [c.predicted[form] - statistics.fmean(c.measured) for c in test.cells.values()]


def form_rows(test: again.Test) -> list[str]:
    out = ["| form | what it is | median absolute error of attainment [95%] | rank correlation [95%] | predicted less "
           "measured, mean | too high in | inside the test's limits |", "|---|---|---|---|---:|---:|---|"]
    for form, what in FORMS.items():
        (error, rank), ((a, b), (c, d)) = again.agreement(test.cells.values(), form), again.intervals(test, form)
        out.append(f"| `{form}` | {what} | {error:.1%} [{a:.1%}, {b:.1%}] | {rank:+.2f} [{c:+.2f}, {d:+.2f}] | "
                   f"{statistics.fmean(apart(test, form)):+.3f} | {sum(x > 0 for x in apart(test, form))} of "
                   f"{len(test.cells)} | {'yes' if again.meets(test, form) else 'no'} |")
    return out


def speed_rows(table: Sequence[tuple[int, list[float], list[float]]]) -> list[str]:
    out = ["| in service | measured | by the power law | the law over the measurement |", "|---:|---|---|---|"]
    for k, seen, law in table:
        over = [b / a for a, b in zip(seen, law)]
        out.append(f"| {k} | {min(seen):.1f} to {max(seen):.1f} | {min(law):.1f} to {max(law):.1f} | "
                   f"{min(over):.0%} to {max(over):.0%} |")
    return out


def cell_rows(test: again.Test, design: Mapping) -> list[str]:
    out = ["| cell | pool | load | stream | measured | `batches` | `steps` | `H10` | `H12` |",
           "|---:|---|---:|---|---:|---:|---:|---:|---:|"]
    for c in design["cells"]:
        x = test.cells[c["cell"]]
        shown = [statistics.fmean(x.measured), *(x.predicted[f] for f in ("batches", "steps", "H10", "H12"))]
        out.append(f"| {c['cell']} | {c['tier']} x{c['replicas']} | {c['load']:.2f} | {c['stream']} | "
                   + " | ".join(f"{v:.3f}" for v in shown) + " |")
    return out


def text_of(test: again.Test, design: Mapping, table: Sequence[tuple[int, list[float], list[float]]]) -> str:
    mean = {f: statistics.fmean(apart(test, f)) for f in FORMS}
    inside = all(again.meets(test, p) for p in PLANTS)
    return "\n".join([
        "# The campaigns' plants on the cells of the GPU test", "",
        "Generated by `testbed/validation_recount/plants_on_cards.py`. **Made after the test's score and not "
        "registered: it decides nothing.** The test's verdicts are in `testbed/gpu/GPU_VALIDATION.md`.", "",
        "The test gave its forms the speed that a session's loops had measured at every number of requests in "
        "service. The plants of H10 and H12 do not have that. They know how long a lone request takes and how many "
        "requests a full replica answers, and join the two by a power law. So the test's verdict on `steps` does not "
        "reach their law. Here the plants' own programs serve the same requests, with these two numbers and the "
        "spread of the sizes from the same loops.", "", *form_rows(test), "",
        f"{'Both plants stay' if inside else 'Not both plants stay'} inside the limits that the test had set for its "
        "forms: an error of at most 25% and a rank correlation of at least 0.8.", "",
        "## The power law beside the measured speeds", "",
        "How many times as fast as with a lone request a replica works: the lowest and the highest of the two "
        "sessions' six pools.", "", *speed_rows(table), "",
        "## Two errors, and what each does to the attainment", "",
        f"- **Without chance a plant promises too much:** {mean['steps'] - mean['batches']:+.3f} on average (`steps` "
        "less `batches`, both with the measured speeds).",
        f"- **The power law promises too little:** {mean['H10'] - mean['steps']:+.3f} without chance (`H10` less "
        f"`steps`), {mean['H12'] - mean['batches']:+.3f} with it (`H12` less `batches`).", "",
        "H10's plant has both errors, and here they go against each other. So its small error does not show that its "
        "law is right.", "",
        "## What this does not cover", "",
        "- **The plants' own constants.** Here the two numbers are each session's. The campaigns took theirs from "
        "other measurements on the same kind of card (`research/plant2/CONSTANTS.md`).",
        "- **The small model,** which was not on these cards.",
        "- **A pool that changes:** other tiers, replicas that come or go, several tenants, a cache.", "",
        "## Per cell", "", "Attainment, a mean over the two sessions.", "", *cell_rows(test, design), ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for x in ("runs", "cells", "out"):
        ap.add_argument(f"--{x}", type=Path, required=True)
    args = ap.parse_args(argv)
    design = again.read_json(args.cells)
    test = with_the_plants(again.gpu(args.runs, args.cells), design, args.runs)
    text = text_of(test, design, list(speeds(design, args.runs)))
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
