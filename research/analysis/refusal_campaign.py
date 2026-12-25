"""PREREG_REFUSAL.md: the runs -> eval/results/metrics_matrix_refusal*.csv.gz.

Two controllers on the design points with AI traffic: LEVEL's, which lets its replicas go as
soon as the load falls, and LEVEL2's, which keeps them. A refused request leaves a twentieth of
its work on the replicas (`light`) or, as in every campaign so far, all of it (`full`). The two
ways of taking turns, and the count of what every refusal is due to, are
exploratory_refusals.py's; nothing here changes them. Every run's demand comes from
REFUSAL_DRAW.json, the public random round that the protocol names (research/registration/
small_draw.py). FROZEN with the pre-registration. A campaign runs once: an experiment that has
its CSV is not run again.

    python refusal_campaign.py                 # all four experiments (4,800 runs)
"""

from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "registration")]
import exploratory_refusals as tool  # noqa: E402
import small_draw  # noqa: E402

PROTOCOL, DRAW = HERE / "PREREG_REFUSAL.md", HERE / "REFUSAL_DRAW.json"
EXPERIMENTS = {"M": "matrix_refusal", "R": "matrix_refusal_mono", "L": "matrix_refusal_lag",
               "O": "matrix_refusal_heldout"}
JOINT, SEPARATE = tool.CORRECTED                        # LEVEL's controller, which lets its replicas go
KEEPER_JOINT, KEEPER_SEPARATE = tool.RATCHET            # LEVEL2's variant, which keeps them
REPLICAS_FIRST, TIER_FIRST = tool.REPLICAS_FIRST, tool.TIER_FIRST
ARMS = {"light": (JOINT, SEPARATE, REPLICAS_FIRST, TIER_FIRST, KEEPER_JOINT, KEEPER_SEPARATE),
        "full": (JOINT, SEPARATE)}


def csv_of(experiment: str) -> Path:
    return tool.EVAL / "results" / f"metrics_{experiment}.csv.gz"


def drawn(run: tool.hconfig.RunSpec, master: str) -> tool.hconfig.RunSpec:
    """The run with its own seed from the draw: one per design point and repetition, whatever the arm."""
    name = "|".join((run.experiment, run.workload, run.tenant_mix, run.cluster_size, f"rep{run.rep}"))
    return replace(run, seed=small_draw.seed_of(master, name))


def jobs(experiment: str, master: str) -> list[tool.Job]:
    """Every arm on every design point and repetition of the experiment file, which names one arm."""
    named = tool.hconfig.expand(tool.hconfig.load(tool.EVAL / "experiments" / f"{experiment}.yaml"))
    runs = [drawn(run, master) for run in named]
    return [tool.Job(plant, tool.on_plant(replace(r, system=arm), plant))
            for plant, arms in ARMS.items() for arm in arms for r in runs]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--processes", type=int, default=7)
    args = ap.parse_args()
    master = small_draw.load(PROTOCOL, DRAW)["master_seed"]
    for experiment in EXPERIMENTS.values():
        if csv_of(experiment).exists():
            print(f"{experiment}: has its runs already")
            continue
        started = time.time()
        with ProcessPoolExecutor(args.processes) as pool:
            rows = pd.DataFrame(list(pool.map(tool.measure, jobs(experiment, master), chunksize=4)))
        tool.write_csv(rows.sort_values(["plant", "system", *tool.CELL_KEYS], ignore_index=True), csv_of(experiment))
        print(f"{experiment}: {len(rows):,} runs in {(time.time() - started) / 60:.1f} min", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
