"""What the models expect of the GPU cells, computed before a cell runs (programme 2, WP19 step 2).

A session computes this on the GPU machine, from the loops it has just run, before its first cell of a model.

  batches   the primary prediction: WP11c's, batch after batch (batch_sim.simulate). A cell's arrivals and the lengths
            of its requests are known, so two runs of it differ only in the client's picks between two replicas:
            REPLICATIONS runs where there are two, one where there is one. A metric is predicted by its mean.
  steps     the declared secondary: the same laws on the counts per 10 s step (queue_sim.fluid), the form that a
            campaign of simulated days can run; a request's lone time is the mean over the cell's own requests
  static    descriptive: the simulator's registered step form (research/jcac_sim/model.py), which judges every step
            by itself, with plant 2's congestion and tail and these pools' measured L0 and capacity

On time means answered within the cells' latency target. Scored: the requests after the warm-up.
"""

from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from multiprocessing import get_context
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
WORKERS = 4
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


def step_plant(cell: Mapping, asks: Sequence[bs.Ask], pool: Mapping, slots: int) -> qs.Plant:
    lone = float(np.mean([batch_fit.mean_request_s(pool["costs"], a.prompt, a.answer) for a in asks]))
    return gpu_fit.plant(pool, cell["tier"], slots, lone)


def by_steps(cell: Mapping, asks: Sequence[bs.Ask], pool: Mapping, slots: int, slo_s: float) -> dict:
    tier, plant = cell["tier"], step_plant(cell, asks, pool, slots)
    out = predict_queue.step_metrics(
        qs.fluid({tier: counts([a.t for a in asks])}, {tier: cell["replicas"]}, plant), 0.0, plant, slo_s)
    return {m: out[m] for m in METRICS}


def by_fresh_steps(cell: Mapping, asks: Sequence[bs.Ask], pool: Mapping, slots: int, slo_s: float) -> dict:
    """by_steps without its memory: every step's requests meet empty replicas, whatever came before."""
    tier, plant = cell["tier"], step_plant(cell, asks, pool, slots)
    each = counts([a.t for a in asks])
    alone = {n: qs.fluid({tier: [n]}, {tier: cell["replicas"]}, plant) for n in sorted({int(n) for n in each if n})}
    slices = [replace(x, t=x.t + i * qs.STEP_S) for i, n in enumerate(each) if n for x in alone[int(n)]]
    out = predict_queue.step_metrics(slices, 0.0, plant, slo_s)
    return {m: out[m] for m in METRICS}


def static(cell: Mapping, times: Sequence[float], pool: Mapping, law: Mapping[str, float], slo_s: float) -> dict:
    form = {**law, "l0_s": pool["l0_s"], "capacity_per_replica_rps": pool["capacity_rps"]}
    scored = [int(n) for n in counts(times)[cs.WARMUP_S // qs.STEP_S:] if n]
    with predict.tier_form(form, slo_s * 1000) as cfg:
        steps = [predict.step_outcome(cfg, cell["replicas"], cell["tier"], n, 0.0) for n in scored]
    n, answers = sum(scored), [b for s in steps for b in s["branches"]]
    return {"attainment": sum(s["within"] for s in steps) / n,
            "mean_latency_s": sum(s["mean_num"] for s in steps) / n / 1000,
            "p95_latency_s": predict._mixture_quantile(answers) / 1000, "throughput_rps": n / predict_queue.SCORED_S}


def asks_of(cell: Mapping, folder: Path, lengths: gpu_fit.Lengths) -> list[bs.Ask]:
    """The cell's requests as its schedule in the folder has them."""
    times, chosen = gpu_load.read_schedule(gpu_load.schedule_file(folder, cell["cell"]))
    return [bs.Ask(t, cell["tier"], *lengths[i]) for t, i in zip(times, chosen, strict=True)]


def predict_cell(cell: Mapping, folder: Path, parameters: Mapping, lengths: gpu_fit.Lengths, law: Mapping,
                 slo_s: float, replications: int = REPLICATIONS) -> dict:
    asks = asks_of(cell, folder, lengths)
    pool, slots, times = parameters["pools"][str(cell["replicas"])], parameters["slots"], [a.t for a in asks]
    return {"cell": cell["cell"], "scored": sum(t >= cs.WARMUP_S for t in times),
            "batches": by_batches(cell, asks, gpu_fit.host(pool, cell["tier"], slots), slo_s, replications),
            "steps": by_steps(cell, asks, pool, slots, slo_s), "static": static(cell, times, pool, law, slo_s)}


def predict_cells(cells: Sequence[Mapping], folder: Path, parameters: Mapping, lengths: gpu_fit.Lengths, slo_s: float,
                  workers: int = WORKERS, replications: int = REPLICATIONS) -> dict[str, dict]:
    """One model's cells, whose schedules are in the folder, on its pools as gpu_fit.fit found them."""
    same = (folder, parameters, lengths, registered_law(), slo_s, replications)
    with ProcessPoolExecutor(workers, get_context("spawn")) as pool:       # the session's own process has threads
        rows = list(pool.map(predict_cell, cells, *([x] * len(cells) for x in same)))
    return {gpu_load.cell_name(p["cell"]): p for p in rows}
