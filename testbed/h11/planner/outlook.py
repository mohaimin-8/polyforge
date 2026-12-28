"""What the live planners of H11 expect of an allocation, and how they choose one (programme 2).

An allocation is r pods of c cores each. Its price is what it costs over the next HORIZON_S seconds plus `kappa` times
the requests that will be late meanwhile. Two models say how many those are:

  forgetting    the service's steady state at the rate that was seen (service_plant.Plant), as H8's planners have it
                (research/hvpa/lattice.py). Requests that wait already do not count, and every pod serves at once;
  remembering   starts from the requests that are in the service now, and lets the line grow or shrink in steps of
                SUB_S. Pods that are not ready serve after START_S. A request is late when the line in front of it
                takes too long. What still waits at the horizon's end has a price too: the time in which the best
                allocation of the node would serve it, and whoever comes meanwhile is late. Without that price a
                planner under a flood gives up: everybody is late anyway, so the smallest allocation looks best.

Three ways to choose among the allocations within reach (lattice.box: at most `width` pods more or fewer, one CPU
level up or down):

  joint   the best pair;
  apart   the best number of pods at the present CPU, and the best CPU at the present number of pods, both at once:
          two controllers with one model that do not know of each other;
  order   the best number of pods at the present CPU, then the best CPU at that new number.

Standard library only: the planner's pod and the twin run this same file.
"""

from __future__ import annotations

from typing import NamedTuple

import lattice
import service_plant

HORIZON_S, SUB_S, START_S = 60.0, 5.0, 5.0
MIN_SPARE = 0.05          # of the best capacity: a line is never expected to take for ever
WAYS = ("joint", "apart", "order")
Pair = tuple[int, float]


class Seen(NamedTuple):
    """What a planner knows when it decides."""
    rate: float           # requests/s, the headroom included
    waiting: float        # requests in the service
    ready: int            # pods that serve
    replicas: int
    cpu: float            # cores per pod


def capacity(plant: service_plant.Plant, r: int, c: float) -> float:
    return r * plant.capacity_rps(c, plant.efficiency_total([c] * r))


def best_capacity(plant: service_plant.Plant) -> float:
    """requests/s of the fastest allocation that the node holds."""
    return max(capacity(plant, r, c) for r in range(lattice.RMIN, lattice.RMAX + 1) for c in plant.cpu_levels
               if lattice.fits(r, c, plant.node_cpu))


def late_share(plant: service_plant.Plant, rate: float, r: int, c: float, wait_s: float) -> float:
    """Of the requests that come at `rate`, the share that r pods of c cores answer too late, after wait_s in line."""
    rho = min(rate / capacity(plant, r, c), service_plant.SATURATION_RHO)
    mean = (plant.unloaded_s(c, plant.efficiency_total([c] * r))
            * service_plant.congestion(rho, plant.congestion_exponent))
    tail = plant.tail_f0 * (1.0 - rho) ** (-plant.tail_b)
    return 1.0 - service_plant.lognormal_cdf(plant.slo_s - wait_s, mean, tail)


def late_remembering(plant: service_plant.Plant, seen: Seen, r: int, c: float) -> float:
    late, line = 0.0, seen.waiting
    for step in range(round(HORIZON_S / SUB_S)):
        pods = min(seen.ready, r) if step * SUB_S < START_S else r
        if not pods:                                             # nobody serves yet
            late, line = late + seen.rate * SUB_S, line + seen.rate * SUB_S
            continue
        mu = capacity(plant, pods, c)
        then = max(0.0, line + (seen.rate - mu) * SUB_S)
        late += seen.rate * SUB_S * late_share(plant, seen.rate, pods, c, 0.5 * (line + then) / mu)
        line = then
    best = best_capacity(plant)
    beyond = line - plant.slo_s * best                           # so many can wait and still be in time
    return late + (beyond * best / max(best - seen.rate, MIN_SPARE * best) if beyond > 0 else 0.0)


def late(plant: service_plant.Plant, seen: Seen, r: int, c: float, remembers: bool) -> float:
    """The late requests of the next HORIZON_S seconds under r pods of c cores."""
    if remembers:
        return late_remembering(plant, seen, r, c)
    return plant.step(seen.rate, [c] * r, HORIZON_S)["late"]


def decide(plant: service_plant.Plant, seen: Seen, width: int, way: str, remembers: bool,
           kappa: float) -> tuple[Pair, dict]:
    """(the chosen (pods, cores per pod), what the log keeps of the decision)."""
    now, node = (seen.replicas, seen.cpu), plant.node_cpu
    rs, cs = lattice.box(plant, *now, width)
    pairs = dict.fromkeys([*((r, c) for r in rs for c in cs if lattice.fits(r, c, node)), now])
    price = {(r, c): r * c * HORIZON_S / 3600.0 * plant.price_core_hr + kappa * late(plant, seen, r, c, remembers)
             for r, c in pairs}

    def best(among: list[Pair]) -> Pair:                         # ties: stay, then the cheaper, then fewer pods
        return min(among, key=lambda p: (price[p], p != now, p[0] * p[1]))

    joint, r = best(list(price)), best([p for p in price if p[1] == now[1]])[0]
    apart = (r, best([p for p in price if p[0] == now[0]])[1])
    # The first knob's move is itself among the pairs, so the second always has one that fits
    choice = {"joint": joint, "apart": apart, "order": best([p for p in price if p[0] == r])}
    if way not in choice:
        raise ValueError(f"no way to choose is called {way!r}")
    fits = apart in price
    return choice[way], {"joint": joint, "apart": apart, "fits": fits,
                         "loss": price[apart] - price[joint] if fits else None}
