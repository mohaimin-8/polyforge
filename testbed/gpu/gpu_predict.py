"""What the models expect of the GPU cells, computed before a cell runs (programme 2, WP19 step 2).

  requests  the primary prediction: WP11c's queue, request by request (queue_sim.simulate), REPLICATIONS runs that
            differ in what nobody knows before: the requests' sizes, drawn from the loops', and the client's picks
            between two replicas. A metric is predicted by its mean over the replications.
  steps     the declared secondary: the same laws on the counts per 10 s step (queue_sim.fluid), the form that a
            campaign of simulated days can run
  static    descriptive: the simulator's registered step form (research/jcac_sim/model.py), which judges every step
            by itself, with plant 2's congestion and tail and these pools' measured L0 and capacity

On time means answered within the cells' latency target. Scored: the requests after the warm-up.

    python gpu_predict.py --parameters loops/parameters.json --cells cells --out cells/predictions.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "validation", HERE.parents[1] / "research" / "plant2"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import cell_schedules as cs  # noqa: E402
import gpu_fit  # noqa: E402
import gpu_load  # noqa: E402
import predict  # noqa: E402
import predict_queue  # noqa: E402
import queue_sim as qs  # noqa: E402

REPLICATIONS = 20
SEED = 20261227
METRICS = ("attainment", "mean_latency_s", "p95_latency_s", "throughput_rps")


def registered_law() -> dict[str, float]:
    """Plant 2's congestion exponent and tail, mode B."""
    import plant

    values = {c.name: c.value for c in plant.constants() if "B" in c.modes.split(",")}
    return {"a": values["congestion_exponent"], "f0": values["p95_tail_f0"], "b": values["p95_tail_b"]}


def by_requests(cell: Mapping, times: Sequence[float], pool: qs.Plant, slo_s: float, replications: int) -> dict:
    tier, sizes = cell["tier"], pool.tiers[cell["tier"]].sizes
    table = [{"warmup": t < cs.WARMUP_S} for t in times]
    runs = []
    for k in range(replications):
        rng = np.random.default_rng([SEED, cell["cell"], k])
        requests = [qs.Request(t, tier, sizes[i]) for t, i in zip(times, rng.integers(len(sizes), size=len(times)))]
        latency, hits = qs.simulate(requests, {tier: cell["replicas"]}, pool, rng)
        runs.append(predict_queue.run_metrics(latency, hits, table, slo_s))
    return {**{m: float(np.mean([r[m] for r in runs])) for m in METRICS},
            "attainment_sd_between_runs": float(np.std([r["attainment"] for r in runs], ddof=1))}


def counts(times: Sequence[float]) -> np.ndarray:
    return np.bincount(np.minimum((np.asarray(times) // qs.STEP_S).astype(int), cs.STEPS - 1), minlength=cs.STEPS)


def by_steps(cell: Mapping, times: Sequence[float], pool: qs.Plant, slo_s: float) -> dict:
    slices = qs.fluid({cell["tier"]: counts(times)}, {cell["tier"]: cell["replicas"]}, pool)
    out = predict_queue.step_metrics(slices, 0.0, pool, slo_s)
    return {m: out[m] for m in METRICS}


def static(cell: Mapping, times: Sequence[float], tier: Mapping, law: Mapping[str, float], slo_s: float) -> dict:
    form = {**law, "l0_s": tier["l0_s"], "capacity_per_replica_rps": tier["capacity_rps"]}
    scored = [int(n) for n in counts(times)[cs.WARMUP_S // qs.STEP_S:] if n]
    with predict.tier_form(form, slo_s * 1000) as cfg:
        steps = [predict.step_outcome(cfg, cell["replicas"], cell["tier"], n, 0.0) for n in scored]
    n, answers = sum(scored), [b for s in steps for b in s["branches"]]
    return {"attainment": sum(s["within"] for s in steps) / n,
            "mean_latency_s": sum(s["mean_num"] for s in steps) / n / 1000,
            "p95_latency_s": predict._mixture_quantile(answers) / 1000, "throughput_rps": n / predict_queue.SCORED_S}


def predict_cell(cell: Mapping, folder: Path, parameters: Mapping, law: Mapping, slo_s: float,
                 replications: int = REPLICATIONS) -> dict:
    times, _ = gpu_load.read_table(folder / "inputs" / f"cell{cell['cell']:02d}.csv.gz")
    pool = gpu_fit.plant(parameters, cell["tier"])
    return {"cell": cell["cell"], "scored": sum(t >= cs.WARMUP_S for t in times),
            "requests": by_requests(cell, times, pool, slo_s, replications),
            "steps": by_steps(cell, times, pool, slo_s),
            "static": static(cell, times, parameters["tiers"][cell["tier"]], law, slo_s)}


def predict_all(folder: Path, parameters_file: Path, workers: int, replications: int = REPLICATIONS) -> dict:
    design, parameters = (json.loads(p.read_text(encoding="utf-8")) for p in (folder / "cells.json", parameters_file))
    if design["slo_s"] != parameters["slo_s"]:
        raise SystemExit("the cells were drawn for another latency target than the parameters give")
    law, cells = registered_law(), design["cells"]
    same = (folder, parameters, law, design["slo_s"], replications)
    with ProcessPoolExecutor(workers) as pool:
        rows = list(pool.map(predict_cell, cells, *([x] * len(cells) for x in same)))
    digest = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (folder / "cells.json", parameters_file)}
    return {"replications": replications, "slo_s": design["slo_s"], "registered_law": law, "sha256": digest,
            "predictions": rows}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--parameters", type=Path, required=True)
    ap.add_argument("--cells", type=Path, required=True, help="gpu_cells.py's folder")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args(argv)
    doc = predict_all(args.cells, args.parameters, args.workers)
    args.out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    for p in doc["predictions"]:
        attained = (f"{form} {p[form]['attainment']:.3f}" for form in ("requests", "steps", "static"))
        print(f"cell {p['cell']:2d}: {', '.join(attained)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
