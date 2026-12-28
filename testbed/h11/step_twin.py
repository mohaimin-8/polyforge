"""The twin that forgets, with H11's arms (programme 2).

H8's twin (research/hvpa/twin.py) judges every step by itself: a step's requests see the service's steady state at its
rate, and what could not be served is gone when the next step begins. This is that model with the arms, the clock and
the prices of queue_twin.py. The two twins differ in that one thing, so the live runs can say what it is worth."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import queue_twin as qt  # noqa: E402


def run(arm: qt.Arm, plant: qt.service_plant.Plant, rates: np.ndarray, kappa: float) -> dict:
    """One run: J, its two parts, and the pods and their cores at every step."""
    cl, usage, waiting = qt.twin.Cluster(node_cpu=plant.node_cpu), {}, 0.0
    cost = late = requests = 0.0
    kept: dict[str, list] = {"pods": [], "cores": []}
    with qt.changed((qt.twin, "STARTUP_S", qt.STARTUP_S)):
        arm.start(cl)
        for k, rate in enumerate(rates):
            now = k * qt.DT_S
            arm.act(cl, qt.View(now, qt.rate_seen(rates, k), waiting, usage), plant)
            cl.tick(now)
            serving = cl.serving(now)
            out = plant.step(float(rate), [p.cpu for p in serving], qt.DT_S)
            late, requests = late + out["late"], requests + out["requests"]
            usage = dict(zip(serving, out["usage"]))
            waiting = min(float(rate) * out["mean_s"], qt.MAX_IN_FLIGHT) if serving else 0.0     # Little's law
            cost += cl.scheduled_cpu() * qt.DT_S / 3600.0 * plant.price_core_hr
            kept["pods"].append(len(cl.pods))
            kept["cores"].append(cl.scheduled_cpu())
    return {"J": cost + kappa * late, "cost": cost, "late": late, "requests": requests,
            "attainment": 1.0 - late / requests if requests else math.nan, **kept}
