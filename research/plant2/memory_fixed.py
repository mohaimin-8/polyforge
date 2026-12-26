"""The best fixed plan in hindsight on the plant with memory (programme 2, H10).

WP1's reference line (research/theory/clairvoyant.py `static_best`) is the best fixed state per tenant inside an equal
share of the cluster, held from the first step and chosen with the whole demand known. Its arrays score every step by
itself. Here a state's late requests come from the tenant's line, served in that state from the first step to the
last, so what a busy step leaves behind counts as it does for the arms. Costs, shares and the objective are WP1's.
"""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parent
for folder in (HERE, RESEARCH / "theory", RESEARCH.parent / "eval"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
import clairvoyant  # noqa: E402
import memory_plant  # noqa: E402
import model  # noqa: E402
import simulate  # noqa: E402
from harness import sim_backend, workloads  # noqa: E402

PRICE_OUT = 0.0             # WP9's objective does not price a refused request beside its violation


def held(config: model.TenantConfig, state: model.TenantState, demands: list[model.Demand], load: float) -> np.ndarray:
    """Per step, the share of the tenant's requests not answered on time while `state` is held throughout."""
    plant = memory_plant.MemoryPlant(load)
    for demand in demands:
        plant.evaluate(config, state, demand)
    return plant.late_shares(plant.lines[config.tenant_id])


def with_memory(tenant: clairvoyant.TenantArrays, config: model.TenantConfig, demands: list[model.Demand],
                load: float, most_replicas: int, most_cache_mb: int) -> clairvoyant.TenantArrays:
    """The tenant's arrays with the late shares of the memory plant for every state inside its share."""
    late = np.ones_like(tenant.violation)
    for r in np.flatnonzero(tenant.replicas <= most_replicas):
        for c in np.flatnonzero(tenant.cache_mb <= most_cache_mb):
            for k, tier in enumerate(model.TIERS):
                if config.knob_admits(int(tenant.cache_mb[c]), tier):
                    state = model.TenantState(int(tenant.replicas[r]), int(tenant.cache_mb[c]), tier)
                    late[:, r, c, k] = held(config, state, demands, load)
    return dataclasses.replace(tenant, violation=late)


def world_with_memory(run, load: float) -> clairvoyant.World:
    """WP1's world of a run, its late shares replaced by those of the memory plant."""
    world = clairvoyant.world_for_run(run)
    share_r, share_c = world.cap_replicas // len(world.tenants), world.cap_cache_mb // len(world.tenants)
    try:
        sim_backend._apply_economy(run.economy)
        sim_backend._apply_model_form(run.model_form)
        ids, buckets, configs, _ = workloads.build(run.workload, run.tenant_mix, run.cluster_size, run.seed, run.steps)
        scored = simulate.jitter_buckets(buckets, run.seed ^ sim_backend._JITTER_SALT)[1:]
        tenants = [with_memory(tenant, configs[tid], [b[tid] for b in scored], load,
                               max(share_r, int(tenant.replicas[0])), share_c)
                   for tid, tenant in zip(ids, world.tenants, strict=True)]
    finally:
        model.set_economy()
        model.set_model_form()
    return dataclasses.replace(world, tenants=tenants)


def best_fixed(run, load: float) -> float:
    """J of the best fixed plan in hindsight, on the memory plant."""
    return float(clairvoyant.static_best(world_with_memory(run, load), PRICE_OUT)[0])
