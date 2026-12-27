"""The queue model's predictions for the WP11c cells (programme 2).

From each cell's request table (cell_schedules.py), the tokens of its prompts
(prompt_tokens.py) and the parameters of the short calibration (queue_fit.py);
nothing measured in a cell takes part.

  batches   the primary prediction: batch_sim.simulate, REPLICATIONS runs that
            differ in what nobody knows before a run: how long the answers
            get (drawn from the calibration's) and Envoy's picks. The
            gateway's cache runs inside: a request looks up when it arrives,
            and a miss is stored when it is answered (cell_hits.py's
            partitions, thresholds and budgets). A metric is predicted by its
            mean over the replications.
  steps     the declared secondary: queue_sim.fluid on the counts per 10 s
            step, a request's lone time being the mean over the cell's own
            prompts; its hits from cell_hits.replay_cell with the form's own
            stays as the delays before an answer is stored.
  apart     descriptive: `batches` with gamma = 0, every pod on a processor
            of its own, to show what the shared host is worth.
  requests  descriptive: the primary as it was planned before the dress
            rehearsal (rehearsal_v3/): queue_sim.simulate, a request's size
            drawn from the calibration's requests whatever its prompt is.

On time means answered within the latency target of WP11 and WP11b, carried
from November's speed of the host to the calibration's (november.py). Scored:
the requests after the warm-up. Every metric is defined as score.measure_run
defines it for a run.

    python predict_queue.py --parameters calibration_v3/parameters.json --cells cells_v3.json \
        --inputs inputs_v3 --tokens prompt_tokens_v3.csv.gz --out predictions_v3.json
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Callable, Mapping, Sequence

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import batch_fit  # noqa: E402
import batch_sim as bs  # noqa: E402
import cell_hits  # noqa: E402
import cell_schedules as cs  # noqa: E402
import november  # noqa: E402
import prompt_tokens  # noqa: E402
import queue_fit  # noqa: E402
import queue_sim as qs  # noqa: E402
from cell_hits import COMPLETION_BYTES, NEIGHBOURS, NeighborIndex, TenantCache  # noqa: E402
from check_run import quantile  # noqa: E402

REPLICATIONS = 60
SEED = 20261227
SCORED_S = cs.DURATION_S - cs.WARMUP_S
PRICE_CORE_HR = 0.526 / 4    # predict.py's default
METRICS = ("mean_latency_s", "p95_latency_s", "attainment", "throughput_rps", "hit_rate")
OneRun = Callable[[np.random.Generator], tuple[Sequence[float], Sequence[bool]]]     # latencies and hits


class CellCache:
    """The gateway's cache over one cell's prompts, a partition per tenant, started empty for every run."""

    def __init__(self, table: Sequence[Mapping], vectors: np.ndarray, docs: Sequence[str], key_bytes: np.ndarray,
                 knob_mb: Mapping[str, int]) -> None:
        self.place: dict[int, tuple[str, int]] = {}
        self.parts: dict[str, dict] = {}
        for tenant in sorted({r["tenant"] for r in table}):
            budget = int(knob_mb[tenant]) * 2 ** 20
            if budget == 0:
                continue                         # a zero budget admits nothing: every lookup misses
            idx = sorted((i for i, r in enumerate(table) if r["tenant"] == tenant),
                         key=lambda i: (table[i]["t"], table[i]["seq"]))
            self.place.update({i: (tenant, j) for j, i in enumerate(idx)})
            rows = np.array([table[i]["vector_row"] for i in idx], dtype=np.int64)
            vec = np.ascontiguousarray(vectors[rows], dtype=np.float32)
            names = [docs[r] for r in rows]
            self.parts[tenant] = {
                "keys": [int(key_bytes[r]) for r in rows], "vectors": vec,
                "options": {"threshold": cell_hits.DEFAULT_THRESHOLD, "capacity": cell_hits.DEFAULT_CAPACITY,
                            "policy": "costaware", "docs": names, "budget_bytes": budget,
                            "tiekeys": np.array([cell_hits.tie_key(d) for d in names], dtype=np.uint64),
                            "neighbors": NeighborIndex(vec, k=NEIGHBOURS)}}

    def empty(self) -> "Filling":
        return Filling(self)


class Filling:
    """One run's cache (queue_sim.Cache)."""

    def __init__(self, cell: CellCache) -> None:
        self.cell = cell
        self.caches = {t: TenantCache(p["vectors"], **p["options"]) for t, p in cell.parts.items()}

    def hit(self, i: int, now: float) -> bool:
        if i not in self.cell.place:
            return False
        tenant, j = self.cell.place[i]
        return bool(self.caches[tenant].lookup(j, now)[0])

    def store(self, i: int, now: float) -> None:
        if i in self.cell.place:
            tenant, j = self.cell.place[i]
            self.caches[tenant].store(j, now, cell_hits.store_cost_usd(COMPLETION_BYTES), COMPLETION_BYTES,
                                      self.cell.parts[tenant]["keys"][j])


def asks_of(table: Sequence[Mapping], tokens: Mapping[int, int], answers: Mapping[str, Sequence[int]],
            rng: np.random.Generator) -> list[bs.Ask]:
    """The cell's requests: their own prompts, and answers as long as any of the calibration's."""
    out = []
    for r in table:
        tier = cs.PINS[r["tenant"]]
        out.append(bs.Ask(float(r["t"]), tier, tokens[r["vector_row"]],
                          answers[tier][int(rng.integers(len(answers[tier])))]))
    return out


def requests_of(table: Sequence[Mapping], plant: qs.Plant, rng: np.random.Generator) -> list[qs.Request]:
    out = []
    for r in table:
        tier = cs.PINS[r["tenant"]]
        sizes = plant.tiers[tier].sizes
        out.append(qs.Request(float(r["t"]), tier, sizes[int(rng.integers(len(sizes)))]))
    return out


def run_metrics(latency: Sequence[float], hits: Sequence[bool], table: Sequence[Mapping], slo_s: float) -> dict:
    """score.measure_run's metrics of one simulated run."""
    scored = [i for i, r in enumerate(table) if not r["warmup"]]
    answered = [latency[i] for i in scored if math.isfinite(latency[i])]
    return {"mean_latency_s": float(np.mean(answered)), "p95_latency_s": quantile(answered, 0.95),
            "attainment": sum(latency[i] <= slo_s for i in scored) / len(scored),
            "throughput_rps": len(answered) / SCORED_S, "hit_rate": sum(hits[i] for i in scored) / len(answered)}


def replicate(cell: Mapping, table: Sequence[Mapping], run: OneRun, slo_s: float, replications: int) -> dict:
    """Every metric's mean over `replications` runs, each with a seed of its own."""
    runs = [run_metrics(*run(np.random.default_rng([SEED, cell["cell"], k])), table, slo_s)
            for k in range(replications)]
    return {**{m: float(np.mean([r[m] for r in runs])) for m in METRICS},
            "attainment_sd_between_runs": float(np.std([r["attainment"] for r in runs], ddof=1))}


def pods_of(cell: Mapping) -> dict[str, int]:
    return dict(zip(("small", "mid"), cell["pools"]))


def by_batches(cell: Mapping, table: Sequence[Mapping], host: bs.Host, tokens: Mapping[int, int],
               answers: Mapping[str, Sequence[int]], cache: CellCache, slo_s: float, replications: int) -> dict:
    def run(rng: np.random.Generator) -> tuple[list[float], list[bool]]:
        return bs.simulate(asks_of(table, tokens, answers, rng), pods_of(cell), host, rng, cache.empty())
    return replicate(cell, table, run, slo_s, replications)


def by_requests(cell: Mapping, table: Sequence[Mapping], plant: qs.Plant, cache: CellCache, slo_s: float,
                replications: int) -> dict:
    def run(rng: np.random.Generator) -> tuple[list[float], list[bool]]:
        return qs.simulate(requests_of(table, plant, rng), pods_of(cell), plant, rng, cache.empty())
    return replicate(cell, table, run, slo_s, replications)


def with_own_prompts(plant: qs.Plant, fitted: Mapping, table: Sequence[Mapping], tokens: Mapping[int, int]) -> qs.Plant:
    """The step form's plant for one cell: a tier's L0 is the mean lone time of the cell's prompts there, with answers
    of the calibration's mean length."""
    tiers = {}
    for name, tier in plant.tiers.items():
        own, p = [tokens[r["vector_row"]] for r in table if cs.PINS[r["tenant"]] == name], fitted["tiers"][name]
        mean = batch_fit.mean_request_s(p["batch"], float(np.mean(own)), float(np.mean(p["answers"]))) if own else None
        tiers[name] = dataclasses.replace(tier, l0_s=mean or tier.l0_s)
    return dataclasses.replace(plant, tiers=tiers)


def counts(table: Sequence[Mapping], keep: Sequence[bool]) -> dict[str, np.ndarray]:
    """Requests per tier and 10 s step, of those that `keep` marks."""
    out = {t: np.zeros(cs.STEPS) for t in qs.CORES}
    for r, k in zip(table, keep):
        if k:
            out[cs.PINS[r["tenant"]]][min(int(r["t"] // qs.STEP_S), cs.STEPS - 1)] += 1
    return out


def stays_by_step(slices: Sequence[qs.Slice]) -> dict[tuple[str, int], float]:
    total: dict[tuple[str, int], tuple[float, float]] = {}
    for x in slices:
        key = (x.tier, int(x.t // qs.STEP_S))
        n, s = total.get(key, (0.0, 0.0))
        total[key] = (n + x.n, s + x.n * (x.wait_s + x.service_s))
    return {k: s / n for k, (n, s) in total.items()}


def mixture_quantile(parts: Sequence[tuple[float, float, float, float]], hits: float, hit_s: float,
                     q: float) -> float:
    """q-quantile of `hits` answers at hit_s and parts (n, wait, mean service, sigma) of shifted lognormals."""
    total = hits + sum(p[0] for p in parts)

    def share(x: float) -> float:
        return ((hits if x >= hit_s else 0.0) + sum(n * qs.lognormal_cdf(x - w, s, g) for n, w, s, g in parts)) / total
    lo, hi = 0.0, 10.0 * (hit_s + max((w + s for _, w, s, _ in parts), default=0.0))
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if share(mid) < q else (lo, mid)
    return hi


def step_metrics(slices: Sequence[qs.Slice], hits: float, plant: qs.Plant, slo_s: float) -> dict:
    """The same metrics from the step form's slices, `hits` of the scored requests answered from the cache."""
    scored = [x for x in slices if x.t >= cs.WARMUP_S]
    here = [x for x in scored if x.wait_s + x.service_s < plant.timeout_s]
    sigma = {t: tier.sigma for t, tier in plant.tiers.items()}
    offered, answered = hits + sum(x.n for x in scored), hits + sum(x.n for x in here)
    within = hits + sum(x.n * qs.lognormal_cdf(slo_s - x.wait_s, x.service_s, sigma[x.tier]) for x in here)
    time_in = hits * plant.hit_s + sum(x.n * (x.wait_s + x.service_s) for x in here)
    return {"mean_latency_s": time_in / answered, "attainment": within / offered,
            "p95_latency_s": mixture_quantile([(x.n, x.wait_s, x.service_s, sigma[x.tier]) for x in here], hits,
                                              plant.hit_s, 0.95),
            "throughput_rps": answered / SCORED_S, "hit_rate": hits / answered}


def by_steps(cell: Mapping, table: Sequence[Mapping], plant: qs.Plant, hits_with: "HitReplay", slo_s: float) -> dict:
    pods = pods_of(cell)
    stays = stays_by_step(qs.fluid(counts(table, [True] * len(table)), pods, plant))
    hits = hits_with(table, lambda tenant, step: stays[(cs.PINS[tenant], step)])
    slices = qs.fluid(counts(table, [not h for h in hits]), pods, plant)
    scored_hits = sum(h for h, r in zip(hits, table) if not r["warmup"])
    return step_metrics(slices, float(scored_hits), plant, slo_s)


class HitReplay:
    """cell_hits.replay_cell with one cell's vectors and knobs."""

    def __init__(self, vectors: np.ndarray, docs: Sequence[str], key_bytes: np.ndarray,
                 knob: Mapping[str, int]) -> None:
        self.args = (vectors, docs, key_bytes, knob)

    def __call__(self, table: Sequence[Mapping], delay_s) -> list[bool]:
        return cell_hits.replay_cell(table, *self.args, delay_s).hits


def cost_usd(cell: Mapping) -> float:
    pods = pods_of(cell)
    return sum(pods[t] * qs.CORES[t] for t in pods) * PRICE_CORE_HR * SCORED_S / 3600.0


def predict_cell(cell: Mapping, inputs: Path, parameters: Path, tokens_file: Path,
                 replications: int = REPLICATIONS) -> dict:
    path = inputs / f"cell{cell['cell']:02d}.csv.gz"
    table = cs.read_table(path)
    fitted = json.loads(parameters.read_text(encoding="utf-8"))
    plant, host, slo_ms = queue_fit.plant(fitted), queue_fit.host(fitted), november.slo_ms(fitted)
    tokens, answers = prompt_tokens.read(tokens_file), {t: p["answers"] for t, p in fitted["tiers"].items()}
    meta = cs.wp6_meta_path()
    known = pd.read_parquet(meta, columns=["doc", "key_bytes"])
    vectors = np.load(str(meta).replace(".meta.parquet", ".f32.npy"), mmap_mode="r")
    docs, key_bytes = known["doc"].tolist(), known["key_bytes"].to_numpy()
    knob = {t: cs.CACHE_KNOB_MB[cell["cache"]] for t in cs.TENANTS}
    cache, slo_s = CellCache(table, vectors, docs, key_bytes, knob), slo_ms / 1000
    cost, scored = cost_usd(cell), sum(not r["warmup"] for r in table)
    head = {"cell": cell["cell"], "slo_ms": slo_ms, "scored_s": SCORED_S, "requests": scored, "cost": cost}
    if not scored:
        return head                              # nothing to predict: score_queue.py leaves the cell out
    own, replay = with_own_prompts(plant, fitted, table, tokens), HitReplay(vectors, docs, key_bytes, knob)
    batches, apart = (by_batches(cell, table, h, tokens, answers, cache, slo_s, replications)
                      for h in (host, dataclasses.replace(host, gamma=0.0)))
    return {**head, **batches, "steps": {**by_steps(cell, table, own, replay, slo_s), "cost": cost},
            "apart": {**apart, "cost": cost},
            "requests_drawn": {**by_requests(cell, table, plant, cache, slo_s, replications), "cost": cost},
            "input_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def predict_all(cells: Path, inputs: Path, parameters: Path, tokens: Path, workers: int,
                replications: int = REPLICATIONS) -> dict:
    design = json.loads(cells.read_text(encoding="utf-8"))["cells"]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        jobs = [pool.submit(predict_cell, c, inputs, parameters, tokens, replications) for c in design]
        predictions = [j.result() for j in jobs]
    p = json.loads(parameters.read_text(encoding="utf-8"))
    return {"rules": {"primary": "batches", "secondary_with_the_same_targets": "steps",
                      "descriptive": ["apart", "requests_drawn"],
                      "slo_ms": november.slo_ms(p), "warmup_s": cs.WARMUP_S, "replications": replications, "seed": SEED,
                      "slots": qs.SLOTS, "timeout_s": qs.TIMEOUT_S, "price_core_hr": PRICE_CORE_HR},
            "parameters": {"sha256": hashlib.sha256(parameters.read_bytes()).hexdigest(), "gamma": p["gamma"],
                           "gamma_batches": p["batches"]["gamma"],
                           "tiers": {t: {k: x[k] for k in ("l0_s", "theta", "batch")} for t, x in p["tiers"].items()}},
            "prompt_tokens_sha256": hashlib.sha256(tokens.read_bytes()).hexdigest(),
            "predictions": predictions}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--parameters", type=Path, required=True)
    ap.add_argument("--cells", type=Path, required=True)
    ap.add_argument("--inputs", type=Path, required=True)
    ap.add_argument("--tokens", type=Path, required=True, help="prompt_tokens.py's counts for these cells")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args(argv)
    out = predict_all(args.cells, args.inputs, args.parameters, args.tokens, args.workers)
    args.out.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    for p in out["predictions"]:
        if not p["requests"]:
            print(f"cell {p['cell']:2d}: no request after the warm-up")
            continue
        print(f"cell {p['cell']:2d}: attainment {p['attainment']:.3f} (steps {p['steps']['attainment']:.3f}, apart "
              f"{p['apart']['attainment']:.3f}), mean {p['mean_latency_s']:.1f} s, hits {p['hit_rate']:.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
