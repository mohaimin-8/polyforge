"""The hosted live design: H8's three arms and the autoscaler pair that the VPA's documentation advises (programme 2).

H8 sets the joint planner (A4) against the per-knob planner (A3) and against the HPA on CPU beside the VPA on CPU (A1),
the pair the VPA's documentation warns against. A2 is what it advises instead: the HPA on a custom metric, here the
request rate through KEDA, beside the same VPA. hvpa_arms.py renders it and the twin tunes its target as it tunes
A1's; H8 left it out for the laptop's time.

  order   the rows of a square in which every arm takes every place once and follows every other arm once. They move
          on by one every BLOCK schedules, so 24 schedules hold every pair of a demand shape and a row;
  target  A2's requests/s per pod: the twin's tuned share of what a pod at the initial CPU serves (twin.HpaVpa).
"""

from __future__ import annotations

import contextlib
import math
import sys
from pathlib import Path
from typing import Iterator, Mapping

HERE = Path(__file__).resolve().parent
for p in (HERE.parent / "hvpa", HERE.parents[1] / "research" / "hvpa"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import live  # noqa: E402
import pilot  # noqa: E402
import service_plant  # noqa: E402

ARMS = ("A4", "A3", "A1", "A2")
ORDERS = tuple(tuple(ARMS[(row + arm) % len(ARMS)] for arm in (0, 1, 3, 2)) for row in range(len(ARMS)))
BLOCK = 12
_three = pilot.contrasts


@contextlib.contextmanager
def changed(*changes: tuple[object, str, object]) -> Iterator[None]:
    """(module, name, value): the names have these values inside the block, and their own again after it."""
    kept = [(module, name, getattr(module, name)) for module, name, _ in changes]
    for module, name, value in changes:
        setattr(module, name, value)
    try:
        yield
    finally:
        for module, name, value in kept:
            setattr(module, name, value)


def order(k: int) -> tuple[str, ...]:
    """Schedule k's run order."""
    return ORDERS[(k + k // BLOCK) % len(ORDERS)]


def rate_target(predictions: Mapping, sigma: float) -> float:
    curve = {name: predictions["plant"][name] for name in ("cpu_per_request_s", "capacity_curve")}
    share = predictions["tuned_targets"][str(sigma)]["rate_default"]
    return share * service_plant.Plant(**curve).capacity_rps(live.INITIAL[1])


def contrasts(predictions: Mapping) -> list[dict]:
    """pilot.contrasts, and each live regime's contrast against A2 after that against A1."""
    gains = {(r["width"], r["sigma"]): r.get("gain_vs_A2", math.nan) for r in predictions["regimes"]}
    out = []
    for c in _three(predictions):
        out.append(c)
        if c["arm"] == "A1":
            out.append({**c, "arm": "A2", "target": rate_target(predictions, c["sigma"]),
                        "gain": gains[(c["width"], c["sigma"])]})
    return out


def every_regime(predictions: Mapping) -> dict:
    """The predictions with every regime of the twin's grid as a live one. On the laptop's time H8 took three of the
    nine, by the twin's index. The hosted machines are many, so nothing has to be chosen."""
    return {**predictions, "live_regimes": [{k: r[k] for k in ("width", "sigma")} for r in predictions["regimes"]]}


def regimes(predictions: Mapping) -> list[tuple[int, float, dict, list[dict]]]:
    """(width, sigma, each arm's target, the regime's contrasts) per live regime."""
    return pilot.regimes(contrasts(predictions))
