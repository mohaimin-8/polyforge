"""PROTOCOL_LOAD.md (H9): the planners programme 2 tuned, compared where the replicas have work.

WP9 and WP14 compare them on workloads that one replica serves, so their planners have next to nothing to
coordinate (research/analysis/EXPLORATORY_RERUNS.md, section 20). Here every request takes `load` times the
work, which is the same as `load` times the requests. load_design.json, frozen with the protocol, fixes the
settings, the arms' configurations, the number of workloads and the tests.

The workloads are new: WP14's sampler draws them from the registered population process, its generator seeded
from this campaign's own master (small_draw.py), and every run's demand seed follows from the same master.
Every arm sees the same demand of a workload. A run that raises is recorded with its error and not run again.

    python load_campaign.py              # every run -> load/runs.csv.gz and load/population.json
    python load_campaign.py --rehearsal --out DIR    # two workloads, a made-up master: gives no result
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
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis")]
import small_draw  # noqa: E402
import wp14_campaign as wp14  # noqa: E402
import exploratory_knobs as knobs  # noqa: E402

PROTOCOL, DESIGN, DRAW = HERE / "PROTOCOL_LOAD.md", HERE / "load_design.json", HERE / "LOAD_DRAW.json"
OUT = HERE / "load"
RUNS, POPULATION = "runs.csv.gz", "population.json"
FIRST_WORKLOAD = 2000               # WP8 has pop000 to pop239, WP14 pop1000 to pop1119
REHEARSAL_MASTER = hashlib.sha256(b"H9 rehearsal: not a registered draw").hexdigest()
REHEARSAL_WORKLOADS = 2
METRICS = ("total_cost_usd", "mean_violation", "mean_jain", "mean_quality_loss")


def load_design() -> dict:
    return json.loads(DESIGN.read_text(encoding="utf-8"))


def draw_workloads(master: str, n: int) -> list[dict]:
    """The first `n` workloads of the population process from this master, under names of their own."""
    return [{**w, "workload": f"pop{FIRST_WORKLOAD + i}"} for i, w in enumerate(wp14.draw_population(master, n))]


def jobs(master: str, design: dict, workloads: list[dict]) -> list[dict]:
    """Every arm of every setting on every workload; one demand seed per workload."""
    return [{"setting": setting, "arm": arm, "workload": w["workload"],
             "seed": small_draw.seed_of(master, f"demand|{w['workload']}")}
            for setting in design["settings"] for arm in design["settings"][setting]["arms"] for w in workloads]


def condition_of(design: dict, setting: str) -> knobs.Condition:
    fields = {k: v for k, v in design["settings"][setting].items() if k != "arms"}
    return knobs.Condition(setting, **fields)


def run(job: dict, design: dict) -> dict:
    """One run: its scores by WP9's objective, what it did with its knobs, and the joint planner's index."""
    condition = condition_of(design, job["setting"])
    log: list[dict] | None = [] if job["arm"] == "joint" else None
    spec = dataclasses.replace(knobs.run_of(condition, job["workload"]), seed=job["seed"], store_timeseries=True)
    params = design["settings"][job["setting"]]["arms"][job["arm"]]
    with knobs.planners_of(condition, log):
        result = knobs.arms.execute(job["arm"], params, spec, condition.budget)
    scores = knobs.protocol.objective(result["metrics"], result["tenants"], condition.quality)
    return {**job, **scores, **{k: result["metrics"][k] for k in METRICS},
            **knobs.use_of_knobs(pd.DataFrame(result["timeseries"])),
            **(knobs.index_of(log) if log is not None else {}), "error": ""}


def run_or_error(job: dict, design: dict) -> dict:
    try:
        return run(job, design)
    except Exception as exc:                    # recorded in the row, never run again
        return {**job, "J": math.nan, "error": f"{type(exc).__name__}: {exc}"}


def write_population(path: Path, workloads: list[dict]) -> None:
    text = json.dumps({"drawn_by": "research/registration/load_campaign.py draw_workloads", "workloads": workloads},
                      indent=1)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def execute(master: str, design: dict, n: int, out: Path, processes: int) -> pd.DataFrame:
    """Draw the workloads, run every job on them and write both files; refuses a folder that has runs."""
    if (out / RUNS).exists():
        raise SystemExit(f"{out / RUNS} exists: the campaign runs once")
    out.mkdir(parents=True, exist_ok=True)
    workloads = draw_workloads(master, n)
    write_population(out / POPULATION, workloads)
    todo = jobs(master, design, workloads)
    with ProcessPoolExecutor(processes, initializer=wp14.use_population, initargs=(str(out / POPULATION),)) as pool:
        rows = pd.DataFrame(list(pool.map(run_or_error, todo, [design] * len(todo))))
    knobs.write_csv(rows, out / RUNS)
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--processes", type=int, default=7)
    ap.add_argument("--rehearsal", action="store_true", help="two workloads from a made-up master seed")
    ap.add_argument("--out", type=Path, help="where a rehearsal writes")
    args = ap.parse_args(argv)
    if args.rehearsal == (args.out is None):
        ap.error("--out names a rehearsal's folder; the campaign itself writes to load/")
    design, started = load_design(), time.time()
    if args.rehearsal:
        rows = execute(REHEARSAL_MASTER, design, REHEARSAL_WORKLOADS, args.out, args.processes)
    else:
        master = small_draw.load(PROTOCOL, DRAW)["master_seed"]
        rows = execute(master, design, int(design["workloads"]), OUT, args.processes)
    failed = int((rows.error != "").sum())
    print(f"{len(rows)} runs, {failed} failed, {(time.time() - started) / 60:.1f} min")
    return 0


if __name__ == "__main__":
    sys.exit(main())
