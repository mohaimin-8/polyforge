"""Exploratory re-runs the journal manuscript quotes -> eval/results/metrics_exploratory_reruns.csv.gz.

`research/paper-jss/` quotes results that no registered campaign measured, each
marked "exploratory" where it stands. The scripts that first produced them, for
the audit of 2026-11-09, were never committed; this module replaces them. Each
part runs registered cells again, on their registered seeds, and changes ONE
thing:

    usage     nothing. The registered arms again, for what their exports do not
              hold: replicas and cache against the cluster caps, tiers used, why
              a step was shed, AI requests offered. It is also the validity
              gate: every registered metric must come back equal.
    caps      the cheapest-tier stack held to the cluster caps by the wrapper
              that caps HPA and KEDA, its registered tuning unchanged.
    latency   a monotone agent latency row (937.5, 2,500 and 3,500 ms on the
              small, mid and large tier; registered: 6,000, 2,500 and 3,500).
    price     the measured GPU price ladder, 1 : 1.475 : 1.518 (registered:
              1 : 10 : 100).
    both      the two changes together: the only part that changes two things,
              to tell what the price ladder's effect owes to the latency row.
    fallback  the never-shedding variant holding its configuration when no
              candidate is affordable (registered: it cuts replicas and cache).
    penalty   the switching penalty at half a replica-step, 0.0067 (registered:
              0.05).

EXPLORATORY: no protocol, no test, no verdict. The record, EXPLORATORY_RERUNS.md,
is built from the committed CSV by analysis_exploratory_reruns.py.

    python exploratory_reruns.py                   # every part, on 6 processes
    python exploratory_reruns.py --processes 4
"""

from __future__ import annotations

import argparse
import gzip
import io
import sys
import time
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
EVAL = HERE.parents[1] / "eval"
sys.path.insert(0, str(EVAL))
import harness  # noqa: E402,F401  (puts the simulator on the path)
import model  # noqa: E402
import simulate  # noqa: E402
from controller import SWITCH_PENALTY_HALF_REPLICA, JCACController  # noqa: E402
from harness import config as hconfig  # noqa: E402
from harness import sim_backend, workloads  # noqa: E402
from harness.systems import SYSTEMS, SystemSpec  # noqa: E402

CSV = EVAL / "results" / "metrics_exploratory_reruns.csv.gz"
JOINTNESS, HELDOUT = "matrix_jointness.yaml", "matrix_heldout.yaml"
PARTS = ("usage", "caps", "latency", "price", "both", "fallback", "penalty")
MAIN_ARMS = ("jcac_converged", "hpa_fair_capped", "keda_fair_capped", "layered_small_tuned", "static_share")
CAPPED, HOLDING, HALF_PENALTY = ("layered_small_tuned_capped", "jcac_tier_floor_hold", "jcac_half_penalty")
MONOTONE_AGENT_ROW = (("agent_latency_large", 3500.0), ("agent_latency_mid", 2500.0),
                      ("agent_latency_small", 937.5))
GPU_LADDER = (("tier_cost_large", 1.518e-4), ("tier_cost_mid", 1.475e-4), ("tier_cost_small", 1.0e-4))
# The registered metrics a `usage` run must reproduce exactly.
METRICS = ("total_cost_usd", "mean_violation", "mean_jain", "mean_excess", "tier_none_step_share")
TIERS = ("none", "small", "mid", "large")


class HoldFallback(JCACController):
    """Holds the interval-start configuration where the registered never-shed
    variant cuts two replicas and a cache level and serves over budget."""

    def _clamped_shed(self, tid: str, base: model.TenantState) -> model.TenantState:
        return base


@dataclass(frozen=True)
class Job:
    part: str
    arm: str
    run: hconfig.RunSpec


def extra_arms() -> dict[str, tuple[SystemSpec, type]]:
    """Arms no campaign registered: name -> (spec, controller class)."""
    joint, floor = SYSTEMS["jcac_converged"], SYSTEMS["jcac_tier_floor"]
    return {
        CAPPED: (SystemSpec("layered_small_capped", tuned_from="hpa", tuned_arm="layered_small_tuned",
                            description="layered_small_tuned inside the cluster caps"), JCACController),
        HOLDING: (floor, HoldFallback),
        HALF_PENALTY: (SystemSpec("jcac", params={**joint.params, "switch_penalty": SWITCH_PENALTY_HALF_REPLICA},
                                  description="jcac_converged at half a replica-step per changed knob"),
                       JCACController),
    }


def _cells(experiment: str) -> list[hconfig.RunSpec]:
    """One RunSpec per cell and rep. The campaigns share seeds across arms, so
    any arm's spec carries the cell's registered seed."""
    spec = hconfig.load(EVAL / "experiments" / experiment)
    return [r for r in hconfig.expand(spec) if r.system == "jcac_converged"]


def jobs(parts: tuple[str, ...]) -> list[Job]:
    main, unseen = _cells(JOINTNESS), _cells(HELDOUT)
    ai_cells = [r for r in main if not r.workload.startswith("crud")]
    compared = (*MAIN_ARMS, CAPPED, "layered_costaware_tuned", "jcac_decoupled")
    arms_of = {"usage": MAIN_ARMS, "latency": compared, "price": compared, "both": compared,
               "caps": (CAPPED,), "fallback": (HOLDING,), "penalty": (HALF_PENALTY,)}
    cells_of = {"caps": main + unseen, "fallback": ai_cells}
    latency, price = {"model_form": MONOTONE_AGENT_ROW}, {"economy": GPU_LADDER}
    change = {"latency": latency, "price": price, "both": {**latency, **price}}
    return [Job(part, arm, replace(cell, system=arm, store_timeseries=True, **change.get(part, {})))
            for part in parts for arm in arms_of[part] for cell in cells_of.get(part, main)]


def could_serve(controller: JCACController, tid: str) -> bool:
    """Whether, in the plan just made, any candidate on a real tier fitted the
    tenant's budget and the cluster caps, the other tenants as finally chosen.
    (The registered `plan_fallback_share` cannot tell: shedding is itself a
    candidate and always affordable, so the fallback never fired.)"""
    chosen, horizons, origin, cost_horizons = controller._last_plan_ctx
    base = chosen[tid] if origin is None else origin[tid]
    budget = controller.configs[tid].hourly_budget_usd * model.CONTROL_INTERVAL_S / 3600.0
    others = controller._others(tid, chosen, horizons, cost_horizons)
    return any(controller._candidate_score(tid, candidate, base, others, horizons, cost_horizons, budget) is not None
               for candidate in controller._lattice(tid, base) if candidate.tier != "none")


@contextmanager
def _installed(arm: str, log: list[dict]) -> Iterator[None]:
    """For one run: the extra arm in the registry, and a controller that notes
    for every shed whether the tenant could have been served. A pooled worker
    runs many jobs, so both are undone whatever happens."""
    spec, base = extra_arms().get(arm, (None, JCACController))

    class Recorder(base):
        def plan(self, *args, **kwargs):
            plans = super().plan(*args, **kwargs)
            log.append({tid: could_serve(self, tid) for tid, entry in plans.items() if entry.state.tier == "none"})
            return plans

    published = simulate.JCACController
    simulate.JCACController = Recorder
    if spec is not None:
        SYSTEMS[arm] = spec
    try:
        yield
    finally:
        simulate.JCACController = published
        if spec is not None:
            del SYSTEMS[arm]


def replica_moves(rows: list[dict]) -> tuple[int, int]:
    """(increases, decreases) of any tenant's replicas between scored steps."""
    ups = downs = 0
    last: dict[str, int] = {}
    for row in rows:
        before = last.get(row["tenant"], row["replicas"])
        ups += row["replicas"] > before
        downs += row["replicas"] < before
        last[row["tenant"]] = row["replicas"]
    return ups, downs


def shed_causes(rows: list[dict], log: list[dict], premium: set[str]) -> dict[str, int]:
    """Tenant-steps on tier "none", by cause: forced (no candidate on a real
    tier fitted the budget and the caps) or chosen (one did)."""
    out = {"shed_forced": 0, "shed_chosen": 0, "shed_forced_premium": 0, "shed_chosen_premium": 0}
    for row in rows:
        if row["tier"] != "none":
            continue
        cause = "shed_chosen" if log[row["step"] - 1][row["tenant"]] else "shed_forced"
        out[cause] += 1
        out[f"{cause}_premium"] += row["tenant"] in premium
    return out


def ai_requests(run: hconfig.RunSpec, buckets: list[dict]) -> float:
    """AI requests offered over the scored steps, on the jittered demand."""
    jittered = simulate.jitter_buckets(buckets, run.seed ^ sim_backend._JITTER_SALT)
    rate = sum(demand.rps.get(kind, 0.0) for bucket in jittered[1:run.steps + 1]
               for demand in bucket.values() for kind in model.AI_KINDS)
    return rate * model.CONTROL_INTERVAL_S


def measure(job: Job) -> dict:
    """One run as one CSV row."""
    run, log = job.run, []
    with _installed(job.arm, log):
        result = sim_backend.execute(run)
    rows, metrics = result["timeseries"], result["metrics"]
    _, buckets, configs, limits = workloads.build(
        run.workload, run.tenant_mix, run.cluster_size, run.seed, run.steps)
    steps: dict[int, list[dict]] = {}
    for row in rows:
        steps.setdefault(row["step"], []).append(row)
    replicas = [sum(r["replicas"] for r in step) for step in steps.values()]
    cache = [sum(r["cache_mb"] for r in step) for step in steps.values()]
    ups, downs = replica_moves(rows)
    premium = {tid for tid, config in configs.items() if config.slo_class == "premium"}
    return {
        "part": job.part, "system": job.arm, "workload": run.workload, "tenant_mix": run.tenant_mix,
        "cluster_size": run.cluster_size, "rep": run.rep, "seed": run.seed,
        **{name: metrics[name] for name in METRICS},
        "ai_shed_request_share": metrics["ai_shed_request_share"], "ai_requests": ai_requests(run, buckets),
        "steps": len(steps), "tenant_steps": len(rows),
        "replica_steps": sum(replicas), "cache_mb_steps": sum(cache), "max_replicas": max(replicas),
        "replica_cap": limits.replicas, "cache_cap_mb": limits.cache_mb,
        "replica_cap_broken": sum(n > limits.replicas for n in replicas),
        "cache_cap_broken": sum(mb > limits.cache_mb for mb in cache),
        "replica_ups": ups, "replica_downs": downs,
        **{f"steps_{tier}": sum(row["tier"] == tier for row in rows) for tier in TIERS},
        **shed_causes(rows, log, premium),
    }


def write_csv(frame: pd.DataFrame, path: Path = CSV) -> None:
    """Gzip with no timestamp or name in its header: equal runs, equal bytes."""
    text = io.StringIO()
    frame.to_csv(text, index=False, lineterminator="\n")
    with open(path, "wb") as raw, gzip.GzipFile("", "wb", fileobj=raw, mtime=0) as out:
        out.write(text.getvalue().encode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--processes", type=int, default=6)
    args = ap.parse_args()
    started, todo = time.time(), jobs(PARTS)
    # The joint controller's runs take a hundred times a baseline's: first, so
    # no process is left with one at the end.
    slow_first = sorted(todo, key=lambda job: not job.arm.startswith("jcac"))
    with ProcessPoolExecutor(args.processes) as pool:
        rows = list(pool.map(measure, slow_first, chunksize=2))
    order = ["part", "system", "workload", "tenant_mix", "cluster_size", "rep"]
    write_csv(pd.DataFrame(rows).sort_values(order, ignore_index=True))
    print(f"{len(rows):,} runs in {(time.time() - started) / 60:.1f} min -> {CSV}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
