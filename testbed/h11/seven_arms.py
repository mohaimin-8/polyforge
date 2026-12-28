"""H11's seven arms, for the twin and for the cluster (programme 2).

  joint      a planner that remembers what waits (planner/outlook.py) and chooses pods and CPU together
  forgets    the same planner without the memory
  order      the memory, but the pods first and then the CPU
  apart      the memory, but pods and CPU at once, neither choice knowing of the other
  keda       KEDA on the request rate, its pods of one size
  keda_vpa   the same, and the Vertical Pod Autoscaler sets the CPU beside it
  fixed      a fixed plan

What can be chosen beforehand about an arm is its setting, a few numbers: a planner's headroom; for KEDA the size of
the first pods, the target as a share of what such a pod can serve, and the window before a pod is taken away; the
fixed plan's pods and cores. h11_plan.py chooses it in the twin, on the same demands for every arm.

H8 priced a late request at 1e-4 USD, 35 times what serving one costs here. At that price a fixed plan that holds the
whole node beats every autoscaler, on H8's demand by a fifth. KAPPA is near the price of the main study instead: there
a late request costs as much as serving 6.6 (`B load` of H10, the joint controller that remembers), here as much as
serving 7.2 (the joint planner in the twin, on the tuning's demands).
"""

from __future__ import annotations

import copy
import itertools
import sys
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "hvpa"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import hvpa_arms  # noqa: E402
import queue_twin  # noqa: E402
from queue_twin import lattice, service_plant  # noqa: E402

KAPPA = 2e-5                         # USD per late request
DEMAND = 0.6                         # of H8's base rate
REACH = lattice.RMAX                 # a planner may ask for any number of pods


class Way(NamedTuple):
    way: str
    remembers: bool


PLANNERS = {"joint": Way("joint", True), "forgets": Way("joint", False), "order": Way("order", True),
            "apart": Way("apart", True)}
ARMS = (*PLANNERS, "keda", "keda_vpa", "fixed")
LABELS = {"joint": "joint", "forgets": "joint, no memory", "order": "pods first, then CPU",
          "apart": "pods and CPU apart", "keda": "KEDA", "keda_vpa": "KEDA + VPA", "fixed": "fixed plan"}
HEADROOMS = (0.7, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)
SIZES, TARGETS, WINDOWS = (0.25, 0.5, 1.0), (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.2), (0.0, 60.0, 300.0)
Setting = tuple[float, ...]


def _rows(arms: tuple[str, ...]) -> tuple[tuple[str, ...], ...]:
    """Williams' design: every arm takes every place, and follows every other arm, equally often (Aust. J. Sci. Res. A
    2, 1949). For an odd number of arms it needs the rows and their mirror images."""
    n = len(arms)
    first = [0, *(x for i in range(1, n // 2 + 1) for x in (i, n - i))][:n]
    rows = [tuple(arms[(x + row) % n] for x in first) for row in range(n)]
    return (*rows, *(row[::-1] for row in rows)) if n % 2 else tuple(rows)


ORDERS = _rows(ARMS)


def _known(arm: str) -> None:
    if arm not in ARMS:
        raise KeyError(f"no arm is called {arm}")


def candidates(arm: str, plant: service_plant.Plant) -> list[Setting]:
    """Every setting that the tuning tries."""
    _known(arm)
    if arm in PLANNERS:
        return [(h,) for h in HEADROOMS]
    if arm == "fixed":
        return [(r, c) for r in range(lattice.RMIN, lattice.RMAX + 1) for c in plant.cpu_levels
                if lattice.fits(r, c, plant.node_cpu)]
    return list(itertools.product(SIZES, TARGETS, WINDOWS))


def first(arm: str, setting: Setting) -> tuple[int, float]:
    """(pods, cores per pod) with which the arm's run begins."""
    _known(arm)
    if arm == "fixed":
        return int(setting[0]), setting[1]
    return queue_twin.INITIAL if arm in PLANNERS else (queue_twin.first_pods(setting[0]), setting[0])


def in_twin(arm: str, setting: Setting, plant: service_plant.Plant) -> queue_twin.Arm:
    _known(arm)
    if arm in PLANNERS:
        return queue_twin.Planner(*PLANNERS[arm], REACH, setting[0], KAPPA)
    if arm == "fixed":
        return queue_twin.Fixed(*first(arm, setting))
    return queue_twin.Keda(plant, *setting, vpa=arm == "keda_vpa")


def _pod(command: list[str]) -> list[dict]:
    """The planner's pod of H8 with another command: its account, its few rights, its size. It ends when it is told to:
    in the pilot it lived on for up to 30 s and moved the service that the next arm had just been given."""
    made = copy.deepcopy(hvpa_arms.planner("joint", 1))
    pod = made[-1]["spec"]["template"]["spec"]
    pod["terminationGracePeriodSeconds"] = 1
    pod["containers"][0]["command"] = command
    return made


def _keda(setting: Setting, plant: service_plant.Plant) -> dict:
    size, share, window = setting
    made = hvpa_arms.keda_rate(share * plant.capacity_rps(size))
    behavior = {"scaleDown": {"stabilizationWindowSeconds": int(window)}}
    return {**made, "spec": {**made["spec"], "advanced": {"horizontalPodAutoscalerConfig": {"behavior": behavior}}}}


def objects(arm: str, setting: Setting, plant: service_plant.Plant) -> list[dict]:
    """The arm's Kubernetes objects. One without a planner keeps an idle pod of the planner's size: in the pilot the
    autoscalers had a quarter of a core more on the node than the planners."""
    _known(arm)
    if arm in PLANNERS:
        way, remembers = PLANNERS[arm]
        return _pod(["python", "-u", "/m/planner_h11.py", "--way", way, "--model",
                     "remembers" if remembers else "forgets", "--width", str(REACH), "--headroom", f"{setting[0]:g}",
                     "--kappa", f"{KAPPA:g}", "--calibration", "/m/calibration.json"])
    idle = _pod(["sleep", "infinity"])[-1:]
    idle[0]["spec"]["template"]["spec"].pop("serviceAccountName")
    if arm == "fixed":
        return idle
    return [*idle, _keda(setting, plant), *([hvpa_arms.vpa()] if arm == "keda_vpa" else [])]
