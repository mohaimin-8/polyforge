"""PROTOCOL_QUEUE.md (H12): what a planner loses that does not carry the waiting requests along, load by load.

H10 compared planners whose model forgets with planners whose model remembers, at two loads and on a plant whose way of
serving missed WP11c's target. Its planners that forget are told the queue all the same. This campaign has four
planners that differ in nothing but what they make of the queue (research/plant2/queue_sight.py): not told, told as if
the requests came again, counted once, carried along. They run at every load of queue_design.json, on the plant that
follows every request (research/plant2/request_plant.py), whose way of serving met that target. The best fixed plan in
hindsight is the line of reference.

Workloads, seeds and rows are made as in H9 and H10, from this campaign's own master. Three columns are new: `waits`,
the share of the tenant-steps after which something waits for a slot; `queue`, how much waits then, over what arrives in
a step; `refused`, the share of the tenant-steps in which the plan turns the requests away. A run that raises is
recorded with its error and not run again.

    python queue_campaign.py --part 3/20 --out PARTS/3      # every 20th run, from the fourth on
    python queue_campaign.py --join PARTS                   # every run there once -> queue/runs.csv.gz, population.json
    python queue_campaign.py --rehearsal ... --out DIR      # two workloads, a made-up master: gives no result
    python queue_campaign.py --explored ... --out DIR       # before the protocol: WP9's held-out workloads, seen before
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Mapping, Sequence

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis"), str(HERE.parent / "plant2")]
import memory_campaign as h10  # noqa: E402
import queue_tuning  # noqa: E402
import request_fixed  # noqa: E402
import request_plant  # noqa: E402
from memory_campaign import h9  # noqa: E402

PROTOCOL, DESIGN, DRAW = HERE / "PROTOCOL_QUEUE.md", HERE / "queue_design.json", HERE / "QUEUE_DRAW.json"
OUT = HERE / "queue"
FIRST_WORKLOAD = 4000               # H10 has pop3000 to pop3399
REHEARSAL_MASTER = hashlib.sha256(b"H12 rehearsal: not a registered draw").hexdigest()
REHEARSAL_WORKLOADS = 2


def load_design() -> dict:
    return json.loads(DESIGN.read_text(encoding="utf-8"))


def draw_workloads(master: str, n: int) -> list[dict]:
    """The first `n` workloads of the population process from this master, under names of their own."""
    return [{**w, "workload": f"pop{FIRST_WORKLOAD + i}"} for i, w in enumerate(h9.draw_workloads(master, n))]


@contextmanager
def noted() -> Iterator[list[tuple[float, float]]]:
    """For every tenant-step of the runs inside the block, how many requests wait for a slot at its end, and how many
    came in it."""
    kept, plain = [], request_plant.RequestPlant

    class Noting(plain):
        def serve(self, config, state, demand) -> None:
            super().serve(config, state, demand)
            line = self.lines[config.tenant_id]
            kept.append((line.waiting, line.steps[-1].offered))
    request_plant.RequestPlant = Noting
    try:
        yield kept
    finally:
        request_plant.RequestPlant = plain


def queue_columns(steps: Sequence[tuple[float, float]], tiers: pd.Series) -> dict[str, float]:
    waiting, came = np.array(steps).T
    return {"waits": float((waiting > 0.0).mean()), "queue": float(waiting.sum() / came.sum()),
            "refused": float((tiers == "none").mean())}


def run(job: Mapping, design: Mapping) -> dict:
    """One run as H10's check has it (request_check.run), with the queue noted; or the J of the best fixed plan."""
    condition = h9.condition_of(design, job["setting"])
    spec = dataclasses.replace(h9.knobs.run_of(condition, job["workload"]), seed=job["seed"], store_timeseries=True)
    if job["arm"] == h10.STATIC:
        return {**job, "J": request_fixed.best_fixed(spec, condition.load), "error": ""}
    queue_tuning.register()
    params = design["settings"][job["setting"]]["arms"][job["arm"]]
    with noted() as steps, request_plant.installed(condition.load), h9.knobs.planners_of(condition, None):
        result = h9.knobs.arms.execute(job["arm"], params, spec, condition.budget)
    scores = h9.knobs.protocol.objective(result["metrics"], result["tenants"], condition.quality)
    return {**job, **scores, **{k: result["metrics"][k] for k in h9.METRICS},
            **queue_columns(steps, pd.DataFrame(result["timeseries"]).tier), "error": ""}


def run_or_error(job: Mapping, design: Mapping) -> dict:
    try:
        return run(job, design)
    except Exception as exc:                    # recorded in the row, never run again
        return {**job, "J": math.nan, "error": f"{type(exc).__name__}: {exc}"}


def run_all(todo: list[dict], design: Mapping, out: Path, processes: int, population: Path | None) -> pd.DataFrame:
    """Every job, on the population of this file or on WP8's; writes the rows."""
    own = {"initializer": h9.wp14.use_population, "initargs": (str(population),)} if population else {}
    with ProcessPoolExecutor(processes, **own) as pool:
        rows = pd.DataFrame(list(pool.map(run_or_error, todo, [design] * len(todo))))
    h9.knobs.write_csv(rows, h10.fresh(out) / h9.RUNS)
    return rows


def execute(master: str, design: Mapping, n: int, out: Path, processes: int, part: str = "0/1") -> pd.DataFrame:
    """Draw the workloads, run every job on them, or those of one part, and write both files."""
    workloads, population = draw_workloads(master, n), h10.fresh(out) / h9.POPULATION
    h9.write_population(population, workloads)
    return run_all(h10.part_of(h9.jobs(master, design, workloads), part), design, out, processes, population)


def parsed(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--processes", type=int, default=7)
    which, how = ap.add_mutually_exclusive_group(), ap.add_mutually_exclusive_group()
    which.add_argument("--rehearsal", action="store_true", help="two workloads from a made-up master seed")
    which.add_argument("--explored", action="store_true", help="WP9's held-out workloads, before the protocol")
    how.add_argument("--part", metavar="I/N", help="only this part of the runs, I from 0")
    how.add_argument("--join", type=Path, metavar="PARTS", help="no run: put the parts in this folder together")
    ap.add_argument("--out", type=Path, help="where a rehearsal, the exploration or a part writes")
    args = ap.parse_args(argv)
    if bool(args.rehearsal or args.explored or args.part) == (args.out is None):
        ap.error("--out names the folder of a rehearsal, the exploration or a part; the campaign writes to queue/")
    return args


def main(argv: list[str] | None = None) -> int:
    args, started = parsed(argv), time.time()
    design, out, part = load_design(), args.out or OUT, args.part or "0/1"
    if args.explored:
        todo = h10.explored_jobs(design)
        rows = (h10.join(args.join, todo, out, None) if args.join
                else run_all(h10.part_of(todo, part), design, h10.fresh(out), args.processes, None))
    else:
        master = REHEARSAL_MASTER if args.rehearsal else h9.small_draw.load(PROTOCOL, DRAW)["master_seed"]
        n = REHEARSAL_WORKLOADS if args.rehearsal else int(design["workloads"])
        if args.join:
            workloads = draw_workloads(master, n)
            rows = h10.join(args.join, h9.jobs(master, design, workloads), out, workloads)
        else:
            rows = execute(master, design, n, out, args.processes, part)
    print(f"{len(rows)} runs, {int((rows.error != '').sum())} failed, {(time.time() - started) / 60:.1f} min")
    return 0


if __name__ == "__main__":
    sys.exit(main())
