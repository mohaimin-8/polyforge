"""PROTOCOL_MEMORY.md (H10): programme 2's comparison once more, on a plant that remembers.

The registered plant judges every 10 s step by itself. Here what a busy step leaves waiting is served in the steps
after it (research/plant2/memory_plant.py). Beside WP9's five arms run its three search planners with a model that
remembers too (research/plant2/memory_planner.py). memory_design.json, frozen with the protocol, fixes the settings,
the arms' configurations, which memory_tuning.py chose on this plant, the number of workloads and the tests.

Workloads, demand seeds and rows are made as in H9 (load_campaign.py), from this campaign's own master: the
workloads are new, and every arm sees the same demand of a workload. The arm `static` is the best fixed plan in
hindsight (research/plant2/memory_fixed.py), a reference line that no controller has. A run that raises is recorded
with its error and not run again.

    python memory_campaign.py              # every run -> memory/runs.csv.gz and memory/population.json
    python memory_campaign.py --rehearsal --out DIR    # two workloads, a made-up master: gives no result
    python memory_campaign.py --explored --out DIR     # before the protocol: WP9's held-out workloads, seen before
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
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis"), str(HERE.parent / "plant2")]
import load_campaign as h9  # noqa: E402
import memory_fixed  # noqa: E402
import memory_planner  # noqa: E402
import memory_plant  # noqa: E402

PROTOCOL, DESIGN, DRAW = HERE / "PROTOCOL_MEMORY.md", HERE / "memory_design.json", HERE / "MEMORY_DRAW.json"
OUT = HERE / "memory"
FIRST_WORKLOAD = 3000               # WP8 has pop000 to pop239, WP14 pop1000 to pop1119, H9 pop2000 to pop2299
STATIC = "static"
INDEXED = ("joint_memory",)         # beside `joint`, whose decisions H9's runner analyses
REHEARSAL_MASTER = hashlib.sha256(b"H10 rehearsal: not a registered draw").hexdigest()
REHEARSAL_WORKLOADS = 2


def load_design() -> dict:
    return json.loads(DESIGN.read_text(encoding="utf-8"))


def draw_workloads(master: str, n: int) -> list[dict]:
    """The first `n` workloads of the population process from this master, under names of their own."""
    return [{**w, "workload": f"pop{FIRST_WORKLOAD + i}"} for i, w in enumerate(h9.draw_workloads(master, n))]


def run(job: dict, design: dict) -> dict:
    """One run as H9 has it, on the plant with memory; or the J of the best fixed plan in hindsight."""
    condition = h9.condition_of(design, job["setting"])
    if job["arm"] == STATIC:
        spec = dataclasses.replace(h9.knobs.run_of(condition, job["workload"]), seed=job["seed"])
        return {**job, "J": memory_fixed.best_fixed(spec, condition.load), "error": ""}
    memory_planner.register()
    with memory_plant.installed(condition.load):
        if job["arm"] not in INDEXED:
            return h9.run(job, design)
        with memory_planner.logged() as log:
            return {**h9.run(job, design), **h9.knobs.index_of(log), "error": ""}


def run_or_error(job: dict, design: dict) -> dict:
    try:
        return run(job, design)
    except Exception as exc:                    # recorded in the row, never run again
        return {**job, "J": math.nan, "error": f"{type(exc).__name__}: {exc}"}


def explored_jobs(design: dict) -> list[dict]:
    """Every arm of every setting on WP9's held-out workloads, which have been looked at, with WP9's own demand."""
    condition = h9.condition_of(design, next(iter(design["settings"])))     # the demand is the same in all of them
    seeds = {w: h9.knobs.run_of(condition, w).seed for w in h9.knobs.protocol.pick_workloads("evaluation")}
    return [{"setting": setting, "arm": arm, "workload": w, "seed": seed}
            for setting, of in design["settings"].items() for arm in of["arms"] for w, seed in seeds.items()]


def fresh(out: Path) -> Path:
    """The folder, made if need be; one that has runs is refused."""
    if (out / h9.RUNS).exists():
        raise SystemExit(f"{out / h9.RUNS} exists: the campaign runs once")
    out.mkdir(parents=True, exist_ok=True)
    return out


def run_all(todo: list[dict], design: dict, out: Path, processes: int, population: Path | None = None) -> pd.DataFrame:
    """Every job, on the population of this file or on WP8's; writes the rows."""
    own = {"initializer": h9.wp14.use_population, "initargs": (str(population),)} if population else {}
    with ProcessPoolExecutor(processes, **own) as pool:
        rows = pd.DataFrame(list(pool.map(run_or_error, todo, [design] * len(todo))))
    h9.knobs.write_csv(rows, fresh(out) / h9.RUNS)
    return rows


def execute(master: str, design: dict, n: int, out: Path, processes: int) -> pd.DataFrame:
    """Draw the workloads, run every job on them and write both files."""
    workloads, population = draw_workloads(master, n), fresh(out) / h9.POPULATION
    h9.write_population(population, workloads)
    return run_all(h9.jobs(master, design, workloads), design, out, processes, population)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--processes", type=int, default=7)
    which = ap.add_mutually_exclusive_group()
    which.add_argument("--rehearsal", action="store_true", help="two workloads from a made-up master seed")
    which.add_argument("--explored", action="store_true", help="WP9's held-out workloads, before the protocol")
    ap.add_argument("--out", type=Path, help="where a rehearsal or the exploration writes")
    args = ap.parse_args(argv)
    if (args.rehearsal or args.explored) == (args.out is None):
        ap.error("--out names the folder of a rehearsal or the exploration; the campaign itself writes to memory/")
    design, started = load_design(), time.time()
    if args.explored:
        rows = run_all(explored_jobs(design), design, fresh(args.out), args.processes)
    elif args.rehearsal:
        rows = execute(REHEARSAL_MASTER, design, REHEARSAL_WORKLOADS, args.out, args.processes)
    else:
        master = h9.small_draw.load(PROTOCOL, DRAW)["master_seed"]
        rows = execute(master, design, int(design["workloads"]), OUT, args.processes)
    failed = int((rows.error != "").sum())
    print(f"{len(rows)} runs, {failed} failed, {(time.time() - started) / 60:.1f} min")
    return 0


if __name__ == "__main__":
    sys.exit(main())
