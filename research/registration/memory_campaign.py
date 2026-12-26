"""PROTOCOL_MEMORY.md (H10): programme 2's comparison once more, on a plant that remembers.

The registered plant judges every 10 s step by itself. Here what a busy step leaves waiting is served in the steps
after it (research/plant2/memory_plant.py). memory_design.json, frozen with the protocol, fixes the settings, the
arms' configurations, which memory_tuning.py chose on this plant, the number of workloads and the tests.

Workloads, demand seeds and rows are made as in H9 (load_campaign.py), from this campaign's own master: the
workloads are new, and every arm sees the same demand of a workload. The arm `static` is the best fixed plan in
hindsight (research/plant2/memory_fixed.py), a reference line that no controller has. A run that raises is recorded
with its error and not run again.

    python memory_campaign.py              # every run -> memory/runs.csv.gz and memory/population.json
    python memory_campaign.py --rehearsal --out DIR    # two workloads, a made-up master: gives no result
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
import memory_plant  # noqa: E402

PROTOCOL, DESIGN, DRAW = HERE / "PROTOCOL_MEMORY.md", HERE / "memory_design.json", HERE / "MEMORY_DRAW.json"
OUT = HERE / "memory"
FIRST_WORKLOAD = 3000               # WP8 has pop000 to pop239, WP14 pop1000 to pop1119, H9 pop2000 to pop2299
STATIC = "static"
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
    with memory_plant.installed(condition.load):
        return h9.run(job, design)


def run_or_error(job: dict, design: dict) -> dict:
    try:
        return run(job, design)
    except Exception as exc:                    # recorded in the row, never run again
        return {**job, "J": math.nan, "error": f"{type(exc).__name__}: {exc}"}


def execute(master: str, design: dict, n: int, out: Path, processes: int) -> pd.DataFrame:
    """Draw the workloads, run every job on them and write both files; refuses a folder that has runs."""
    if (out / h9.RUNS).exists():
        raise SystemExit(f"{out / h9.RUNS} exists: the campaign runs once")
    out.mkdir(parents=True, exist_ok=True)
    workloads = draw_workloads(master, n)
    population = out / h9.POPULATION
    h9.write_population(population, workloads)
    todo = h9.jobs(master, design, workloads)
    with ProcessPoolExecutor(processes, initializer=h9.wp14.use_population, initargs=(str(population),)) as pool:
        rows = pd.DataFrame(list(pool.map(run_or_error, todo, [design] * len(todo))))
    h9.knobs.write_csv(rows, out / h9.RUNS)
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--processes", type=int, default=7)
    ap.add_argument("--rehearsal", action="store_true", help="two workloads from a made-up master seed")
    ap.add_argument("--out", type=Path, help="where a rehearsal writes")
    args = ap.parse_args(argv)
    if args.rehearsal == (args.out is None):
        ap.error("--out names a rehearsal's folder; the campaign itself writes to memory/")
    design, started = load_design(), time.time()
    if args.rehearsal:
        rows = execute(REHEARSAL_MASTER, design, REHEARSAL_WORKLOADS, args.out, args.processes)
    else:
        master = h9.small_draw.load(PROTOCOL, DRAW)["master_seed"]
        rows = execute(master, design, int(design["workloads"]), OUT, args.processes)
    failed = int((rows.error != "").sum())
    print(f"{len(rows)} runs, {failed} failed, {(time.time() - started) / 60:.1f} min")
    return 0


if __name__ == "__main__":
    sys.exit(main())
