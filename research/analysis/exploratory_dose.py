"""Programme 2's dose-response pilot with light refusals -> eval/results/metrics_exploratory_dose.csv.gz.

The pilot (research/theory/dose_response_pilot.py) measured what joint search gains over
per-knob search on programme 1's plant in 25 regimes: five step widths, and five shares of
an AI request's work that lands on the replicas (kappa). On a step that refuses, that plant
still charges the replicas the full work of each AI request, as if a model had answered it.
The pilot runs here again, on its own regimes, arms and seeds:

    unchanged   step width 2 under the uniform tenant mix, as the pilot ran it. It is the
                validity gate: J must come back equal.
    refused     a refused AI request takes a twentieth of its replica work (the `refused`
                part of exploratory_reruns.py). The planners plan with the same plant.

EXPLORATORY: no protocol, no test, no verdict. Section 18 of EXPLORATORY_RERUNS.md is
built from the committed CSV by analysis_exploratory_dose.py.

    python exploratory_dose.py                    # about 5.5 core-hours, on 7 processes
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
THEORY = HERE.parent / "theory"
for folder in (THEORY, HERE):
    sys.path.insert(0, str(folder))
from exploratory_reruns import EVAL, REFUSED_WORK, write_csv  # noqa: E402  (puts the harness on the path)
import dose_response_pilot as pilot  # noqa: E402
from harness import config as hconfig  # noqa: E402

CSV = EVAL / "results" / "metrics_exploratory_dose.csv.gz"
GATE_WIDTH, GATE_MIX = 2, "uniform"
CELL_KEYS = ("kappa", "width", "search", "workload", "tenant_mix")


@dataclass(frozen=True)
class Job:
    part: str
    kappa: float
    run: hconfig.RunSpec


def _in_gate(run: hconfig.RunSpec) -> bool:
    return run.tenant_mix == GATE_MIX and run.system.startswith(f"x_w{GATE_WIDTH}_")


def jobs() -> list[Job]:
    """The gate and the changed runs, the widest steps first: their runs take the longest."""
    runs = pilot.jobs()
    changed = [Job("refused", kappa, replace(run, model_form=tuple(sorted((*run.model_form, *REFUSED_WORK)))))
               for kappa, run in runs]
    return changed + [Job("unchanged", kappa, run) for kappa, run in runs if _in_gate(run)]


def measure(job: Job) -> dict:
    """One run as one CSV row: what the pilot records, without its clock."""
    row = pilot.run_one((job.kappa, job.run))
    return {"part": job.part, **{name: value for name, value in row.items() if name != "wall_s"}}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--processes", type=int, default=7)
    args = ap.parse_args()
    started = time.time()
    with ProcessPoolExecutor(args.processes) as pool:
        rows = pd.DataFrame(list(pool.map(measure, jobs())))
    write_csv(rows.sort_values(["part", *CELL_KEYS], ignore_index=True), CSV)
    print(f"{len(rows):,} runs in {(time.time() - started) / 60:.1f} min", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
