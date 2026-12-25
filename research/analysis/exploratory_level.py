"""The level-field campaigns with light refusals -> eval/results/metrics_exploratory_level.csv.gz.

LEVEL, LEVEL_LAG and LEVEL2 compare arms that may refuse AI requests (the joint
controllers, their decoupled search, the stacks with a budget gate) with arms
that never do. On a step that refuses, their plant still charges the replicas
the full work of each AI request, as if a model had answered it. Every arm that
may refuse runs here again, on its registered cells and seeds:

    published   nothing changed: repetition 0 on the small cluster and four
                windows of each trace. It is the validity gate: every metric
                must come back equal.
    refused     a refused AI request takes a twentieth of its replica work (the
                `refused` part of exploratory_reruns.py). The planners plan with
                the same plant; no arm is tuned again.

An arm that never refuses keeps its registered runs: the change cannot reach it.

EXPLORATORY: no protocol, no test, no verdict. Section 15 of EXPLORATORY_RERUNS.md
is built from the committed CSV by analysis_exploratory_level.py.

    python exploratory_level.py                                   # everything: about 3 h on 7 processes
    python exploratory_level.py --experiments matrix_level2       # one experiment; the others' rows are kept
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

CSV = EVAL / "results" / "metrics_exploratory_level.csv.gz"
# The confirmatory re-test first, then the campaigns it followed.
EXPERIMENTS = ("matrix_level2", "matrix_level2_gpu", "matrix_level2_mono", "matrix_level2_lag",
               "matrix_level2_heldout", "matrix_level2_trace", "matrix_level_lag2", "matrix_level_inst2",
               "matrix_level", "matrix_level_heldout", "matrix_level_mono", "matrix_level_lag",
               "matrix_level_trace")
REFUSING = ("jcac_level_ratchet", "jcac_level_ratchet_decoupled", "jcac_level", "jcac_level_decoupled",
            "jcac_converged", "layered_small_level_gated", "layered_costaware_gpu_gated",
            "layered_small_gpu_gated")
GATE_WINDOWS = tuple(f"burstgpt96_w{i:02d}" for i in range(4))
CELL_KEYS = ("workload", "tenant_mix", "cluster_size", "rep")
METRICS = ("total_cost_usd", "mean_violation", "mean_jain", "mean_excess", "tier_none_step_share",
           "budget_overrun_step_share", "shed_request_share", "cost_per_served_request", "steps")


@dataclass(frozen=True)
class Job:
    part: str
    run: hconfig.RunSpec


def _in_gate(run: hconfig.RunSpec) -> bool:
    if run.workload.startswith("burstgpt96"):
        return run.workload in GATE_WINDOWS
    return run.rep == 0 and run.cluster_size == "small"


def jobs(experiment: str) -> list[Job]:
    spec = hconfig.load(EVAL / "experiments" / f"{experiment}.yaml")
    runs = [r for r in hconfig.expand(spec) if r.system in REFUSING]
    light = [replace(r, model_form=tuple(sorted((*r.model_form, *REFUSED_WORK)))) for r in runs]
    return [Job("published", r) for r in runs if _in_gate(r)] + [Job("refused", r) for r in light]


def measure(job: Job) -> dict:
    """One run as one CSV row."""
    run, metrics = job.run, sim_backend.execute(job.run)["metrics"]
    return {"experiment": run.experiment, "part": job.part, "system": run.system,
            **{key: getattr(run, key) for key in CELL_KEYS}, "seed": run.seed,
            **{name: metrics[name] for name in METRICS}}


def with_kept(fresh: pd.DataFrame, experiment: str, path: Path = CSV) -> pd.DataFrame:
    """The fresh runs of one experiment beside the runs of the others on disk."""
    if not path.exists():
        return fresh
    kept = pd.read_csv(path, float_precision="round_trip")
    return pd.concat([kept[kept.experiment != experiment], fresh], ignore_index=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--processes", type=int, default=7)
    ap.add_argument("--experiments", nargs="+", choices=EXPERIMENTS, default=list(EXPERIMENTS))
    args = ap.parse_args()
    order = ["experiment", "part", "system", *CELL_KEYS]
    with ProcessPoolExecutor(args.processes) as pool:
        for experiment in args.experiments:
            started = time.time()
            # The planners' runs take a hundred times a stack's: first, so no process is left with one at the end.
            todo = sorted(jobs(experiment), key=lambda job: not job.run.system.startswith("jcac"))
            rows = pd.DataFrame(list(pool.map(measure, todo)))
            write_csv(with_kept(rows, experiment).sort_values(order, ignore_index=True), CSV)
            print(f"{experiment}: {len(rows):,} runs in {(time.time() - started) / 60:.1f} min", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
