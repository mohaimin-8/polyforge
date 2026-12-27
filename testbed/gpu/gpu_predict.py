"""What the models expect of the GPU cells, computed before a cell runs (programme 2, WP19 step 2).

  batches   the primary prediction: WP11c's, batch after batch (batch_sim.simulate). A cell's arrivals and the lengths
            of its requests are known, so two runs of it differ only in the client's picks between two replicas:
            REPLICATIONS runs where there are two, one where there is one. A metric is predicted by its mean.
  steps     the declared secondary: the same laws on the counts per 10 s step (queue_sim.fluid), the form that a
            campaign of simulated days can run; a request's lone time is the mean over the cell's own requests
  static    descriptive: the simulator's registered step form (research/jcac_sim/model.py), which judges every step
            by itself, with plant 2's congestion and tail and these pools' measured L0 and capacity

On time means answered within the cells' latency target. Scored: the requests after the warm-up.

    python gpu_predict.py --parameters loops/parameters.json --cells cells --out cells/predictions.json
"""

from __future__ import annotations

import argparse
import dataclasses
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

import batch_fit  # noqa: E402
import batch_sim as bs  # noqa: E402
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


def by_batches(cell: Mapping, asks: Sequence[bs.Ask], host: bs.Host, slo_s: float, replications: int) -> dict:
    table, runs = [{"warmup": a.t < cs.WARMUP_S} for a in asks], []
    for k in range(replications if cell["replicas"] > 1 else 1):
        rng = np.random.default_rng([SEED, cell["cell"], k])
        latency, hits = bs.simulate(asks, {cell["tier"]: cell["replicas"]}, host, rng)
        runs.append(predict_queue.run_metrics(latency, hits, table, slo_s))
    attained = [r["attainment"] for r in runs]
    return {**{m: float(np.mean([r[m] for r in runs])) for m in METRICS},
            "attainment_sd_between_runs": float(np.std(attained, ddof=1)) if len(runs) > 1 else 0.0}


def counts(times: Sequence[float]) -> np.ndarray:
    return np.bincount(np.minimum((np.asarray(times) // qs.STEP_S).astype(int), cs.STEPS - 1), minlength=cs.STEPS)


def by_steps(cell: Mapping, asks: Sequence[bs.Ask], pool: qs.Plant, costs: Mapping, slo_s: float) -> dict:
    tier = cell["tier"]
    lone = float(np.mean([batch_fit.mean_request_s(costs, a.prompt, a.answer) for a in asks]))
    own = dataclasses.replace(pool, tiers={tier: dataclasses.replace(pool.tiers[tier], l0_s=lone)})
    out = predict_queue.step_metrics(qs.fluid({tier: counts([a.t for a in asks])}, {tier: cell["replicas"]}, own), 0.0,
                                     own, slo_s)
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


def predict_cell(cell: Mapping, folder: Path, parameters: Mapping, lengths: gpu_fit.Lengths, law: Mapping,
                 slo_s: float, replications: int = REPLICATIONS) -> dict:
    times, chosen = gpu_load.read_table(folder / "inputs" / f"cell{cell['cell']:02d}.csv.gz")
    asks = [bs.Ask(t, cell["tier"], *lengths[i]) for t, i in zip(times, chosen, strict=True)]
    fitted = parameters["tiers"][cell["tier"]]
    return {"cell": cell["cell"], "scored": sum(t >= cs.WARMUP_S for t in times),
            "batches": by_batches(cell, asks, gpu_fit.host(parameters, cell["tier"]), slo_s, replications),
            "steps": by_steps(cell, asks, gpu_fit.plant(parameters, cell["tier"]), fitted["costs"], slo_s),
            "static": static(cell, times, fitted, law, slo_s)}


def predict_all(folder: Path, parameters_file: Path, workers: int, replications: int = REPLICATIONS) -> dict:
    design, parameters = (json.loads(p.read_text(encoding="utf-8")) for p in (folder / "cells.json", parameters_file))
    if design["slo_s"] != parameters["slo_s"]:
        raise SystemExit("the cells were drawn for another latency target than the parameters give")
    law, cells = registered_law(), design["cells"]
    same = (folder, parameters, gpu_fit.read_lengths(parameters_file.parent), law, design["slo_s"], replications)
    with ProcessPoolExecutor(workers) as pool:
        rows = list(pool.map(predict_cell, cells, *([x] * len(cells) for x in same)))
    digest = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
              for p in (folder / "cells.json", parameters_file, parameters_file.parent / "lengths.csv.gz")}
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
        attained = (f"{form} {p[form]['attainment']:.3f}" for form in ("batches", "steps", "static"))
        print(f"cell {p['cell']:2d}: {', '.join(attained)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
