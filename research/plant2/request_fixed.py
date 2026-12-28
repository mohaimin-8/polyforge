"""The best fixed plan in hindsight on the plant that follows every request (programme 2, a check of H10).

The reference is H10's (memory_fixed.py): for every tenant the best fixed state inside an equal share of the cluster,
held from the first step and chosen with the whole demand known. Here a state is judged request by request, on the
requests that the arms meet.

To judge all of them so would take too long, and there is no need to. A request that comes in some step and is on time
is served within that step and its target, and no request costs its replica less time than in a full one, its prompt
included. So the requests of a few steps that can be on time are at most those that the pool's time is enough for, and
the rest are late whatever happens.
With its cost this gives a value that a state cannot fall below. States are judged from the lowest such value on, until
the next one is no lower than the best value found: then none of the others can be better.

With the same servers a smaller cache gets the same requests and some more. By chance a few of them may still find a
better place, so it is taken to leave at most SLACK fewer late than the larger cache, which is judged first.
"""

from __future__ import annotations

import dataclasses
import math
import sys
from functools import partial
from pathlib import Path
from typing import Callable, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import request_plant  # noqa: E402
from memory_fixed import PRICE_OUT, clairvoyant, model, sim_backend, simulate, workloads  # noqa: E402
from request_plant import SLOTS, STEP_S  # noqa: E402

SPANS = (1, 4, 16)                              # steps whose requests are weighed together, beside all of them
SLACK = 1.0                                     # in late shares of a step, summed over a run; the most seen was 0.21
Group = tuple[float, np.ndarray, np.ndarray]    # seconds, and cumulated from zero: work, and shares of the steps


def groups_of(came: Sequence[tuple[int, np.ndarray]], span: int) -> list[Group]:
    """The missed requests of every `span` steps, ordered by the work that they take for their share of a step."""
    out = []
    for some in (came[at:at + span] for at in range(0, len(came), span)):
        size = np.concatenate([missed[:, 1] for _, missed in some])
        share = np.concatenate([np.full(len(missed), 1.0 / max(n, 1)) for n, missed in some])
        order = np.argsort(size / share, kind="stable")
        out.append((len(some) * STEP_S, *(np.concatenate([[0.0], np.cumsum(x[order])]) for x in (size, share))))
    return out


def least_late(groups: Sequence[Sequence[Group]], speeds: np.ndarray, target_s: float) -> np.ndarray:
    """For pools of these full speeds, the least that the late shares of all steps can add up to."""
    return np.max([sum(share[-1] - np.interp(speeds * (seconds + target_s), work, share)
                       for seconds, work, share in of_span) for of_span in groups], axis=0)


def floors(tenant: clairvoyant.TenantArrays, config: model.TenantConfig, demands: Sequence[model.Demand],
           plant: request_plant.RequestPlant) -> np.ndarray:
    """least_late for every state (replicas, cache, tier)."""
    out = np.zeros(tenant.cost.shape[1:])
    for c, cache_mb in enumerate(tenant.cache_mb):
        came = [plant.arrivals(config.tenant_id, s, demand, int(cache_mb)) for s, demand in enumerate(demands)]
        groups = [groups_of(came, span) for span in (*SPANS, len(came))]
        for k, tier in enumerate(model.TIERS):
            speed = 0.0 if tier == "none" else plant.services[tier].rate(SLOTS, 1)
            out[:, c, k] = least_late(groups, speed * tenant.replicas, request_plant.target_of(config))
    return out


def held(config: model.TenantConfig, state: model.TenantState, demands: Sequence[model.Demand],
         plant: request_plant.RequestPlant) -> np.ndarray:
    """memory_fixed.held on a plant that has served nobody yet: the late shares while `state` is held throughout."""
    for demand in demands:
        plant.serve(config, state, demand)
    return plant.late_shares(plant.lines[config.tenant_id])


def with_requests(tenant: clairvoyant.TenantArrays, config: model.TenantConfig, demands: Sequence[model.Demand],
                  new_plant: Callable[[], request_plant.RequestPlant], most: tuple[int, int]
                  ) -> clairvoyant.TenantArrays:
    """The tenant's arrays with the late shares of every state that can be the best with at most `most` replicas and
    MB of cache. In the others every request counts as late, as in H10 outside the share."""
    inside = (tenant.replicas <= most[0])[:, None, None] & (tenant.cache_mb <= most[1])[None, :, None]
    price = np.where(inside, tenant.cost.sum(axis=0) / clairvoyant.C0, math.inf)
    floor = floors(tenant, config, demands, new_plant())
    late, least = np.ones_like(tenant.violation), math.inf
    while True:
        lowest = price + clairvoyant.VIOLATION_WEIGHT * floor
        r, c, k = np.unravel_index(np.argmin(lowest), lowest.shape)
        if lowest[r, c, k] >= least:
            return dataclasses.replace(tenant, violation=late)
        c = np.flatnonzero(lowest[r, :, k] < least)[-1]
        replicas, cache_mb, tier = int(tenant.replicas[r]), int(tenant.cache_mb[c]), model.TIERS[k]
        if config.knob_admits(cache_mb, tier):
            late[:, r, c, k] = held(config, model.TenantState(replicas, cache_mb, tier), demands, new_plant())
            total = late[:, r, c, k].sum()
            least = min(least, price[r, c, k] + clairvoyant.VIOLATION_WEIGHT * total)
            floor[r, :c, k] = np.maximum(floor[r, :c, k], total - SLACK)
        price[r, c, k] = math.inf                   # done with


def without_percentiles(run):
    """The same run with the registered model's 95th percentile in its short form. WP1's arrays hold what each state
    costs, which no latency enters; the long form takes most of the time that they need."""
    return dataclasses.replace(run, model_form=tuple({**dict(run.model_form), "mixture_p95": 0}.items()))


def world_with_requests(run, load: float, reading: float = 1.0) -> clairvoyant.World:
    """WP1's world of a run, its late shares replaced by those of this plant."""
    world, seed = clairvoyant.world_for_run(without_percentiles(run)), run.seed ^ sim_backend._JITTER_SALT
    share_r, share_c = world.cap_replicas // len(world.tenants), world.cap_cache_mb // len(world.tenants)
    new_plant = partial(request_plant.RequestPlant, load, seed, reading)
    try:
        sim_backend._apply_economy(run.economy)
        sim_backend._apply_model_form(run.model_form)
        ids, buckets, configs, _ = workloads.build(run.workload, run.tenant_mix, run.cluster_size, run.seed, run.steps)
        scored = simulate.jitter_buckets(buckets, seed)[1:]
        tenants = [with_requests(tenant, configs[tid], [b[tid] for b in scored], new_plant,
                                 (max(share_r, int(tenant.replicas[0])), share_c))
                   for tid, tenant in zip(ids, world.tenants, strict=True)]
    finally:
        model.set_economy()
        model.set_model_form()
    return dataclasses.replace(world, tenants=tenants)


def best_fixed(run, load: float, reading: float = 1.0) -> float:
    """J of the best fixed plan in hindsight, every request followed by itself."""
    return float(clairvoyant.static_best(world_with_requests(run, load, reading), PRICE_OUT)[0])
