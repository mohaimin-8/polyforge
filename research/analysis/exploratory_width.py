"""WIDTH with light refusals -> eval/results/metrics_exploratory_width.csv.gz.

WIDTH (PREREG_WIDTH.md) asks when coordination pays: joint and decoupled search,
each on the rate-limited lattice and on a wide one. On a step that refuses, its
plants still charge the replicas the full work of each AI request, as if a model
had answered it. The two plants whose replicas carry AI work run here again:

    unchanged   repetition 0 on the small cluster, as registered. It is the
                validity gate: every metric must come back equal.
    refused     a refused AI request takes a twentieth of its replica work (the
                `refused` part of exploratory_reruns.py). The planners plan with
                the same plant.

On the live-fitted plant no AI request ever loads a replica, so the change cannot
reach it and its registered runs stand.

EXPLORATORY: no protocol, no test, no verdict. Section 17 of EXPLORATORY_RERUNS.md
is built from the committed CSV by analysis_exploratory_width.py.

    python exploratory_width.py                    # both plants, on 7 processes
    python exploratory_width.py --processes 4
"""

from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from exploratory_reruns import EVAL, REFUSED_WORK, write_csv  # noqa: E402  (puts the harness on the path)
from harness import config as hconfig  # noqa: E402
from harness import sim_backend  # noqa: E402

CSV = EVAL / "results" / "metrics_exploratory_width.csv.gz"
PLANTS = ("published", "coupled")
CELL_KEYS = ("workload", "tenant_mix", "cluster_size", "rep")
METRICS = ("total_cost_usd", "mean_violation", "mean_jain", "mean_excess", "tier_none_step_share",
           "clamp_violation_step_share", "coordination_disagreement_share")


@dataclass(frozen=True)
class Job:
    plant: str
    part: str
    run: hconfig.RunSpec


def registered_runs(plant: str) -> list[hconfig.RunSpec]:
    return hconfig.expand(hconfig.load(EVAL / "experiments" / f"matrix_width_{plant}.yaml"))


def with_light_refusals(run: hconfig.RunSpec) -> hconfig.RunSpec:
    return replace(run, model_form=tuple(sorted((*run.model_form, *REFUSED_WORK))))


def jobs(plant: str) -> list[Job]:
    runs = registered_runs(plant)
    gate = [Job(plant, "unchanged", r) for r in runs if r.rep == 0 and r.cluster_size == "small"]
    return gate + [Job(plant, "refused", with_light_refusals(r)) for r in runs]


def measure(job: Job) -> dict:
    """One run as one CSV row."""
    run, metrics = job.run, sim_backend.execute(job.run)["metrics"]
    return {"plant": job.plant, "part": job.part, "system": run.system,
            **{key: getattr(run, key) for key in CELL_KEYS}, "seed": run.seed,
            **{name: metrics[name] for name in METRICS}}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--processes", type=int, default=7)
    args = ap.parse_args()
    # The wide lattice's runs take the longest: first, so no process is left with one at the end.
    todo = sorted((job for plant in PLANTS for job in jobs(plant)), key=lambda job: "wide" not in job.run.system)
    started = time.time()
    with ProcessPoolExecutor(args.processes) as pool:
        rows = pd.DataFrame(list(pool.map(measure, todo, chunksize=4)))
    write_csv(rows.sort_values(["plant", "part", "system", *CELL_KEYS], ignore_index=True), CSV)
    print(f"{len(rows):,} runs in {(time.time() - started) / 60:.1f} min", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
