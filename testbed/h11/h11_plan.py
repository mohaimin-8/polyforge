"""What is fixed before H11's live runs (programme 2).

  settings   every arm's setting for each volatility of the demand: of all candidates (seven_arms.candidates) the one
             with the lowest mean J in the twin that holds every request, all arms on the same 48 demands;
  plan       the schedules: every shape at every volatility equally often, each with a seed of its own, and the seven
             arms in an order from seven_arms.ORDERS, every order equally often (or once more than another);
  expected   what the two twins say about every run of a plan. The one that holds every request also draws the pod to
             which a request goes, so its J is the mean over ROUTINGS draws. The one that forgets has no such draw.
"""

from __future__ import annotations

import itertools
import multiprocessing
import statistics
import sys
from pathlib import Path
from typing import Iterable, Mapping, NamedTuple, Sequence

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import queue_twin  # noqa: E402
import seven_arms  # noqa: E402
import step_twin  # noqa: E402

CALIBRATION = HERE / "calibration"    # of the kind of machine that GitHub gives most often (h11.refusal)
PLANT = queue_twin.service_plant.from_calibration(CALIBRATION / "calibration.json")
SIGMAS = (0.05, 0.2, 0.4)
TUNING_SEEDS = tuple(range(300_000, 300_008))
SEEDS = (1_000_000, 2**31)           # a plan's demands: none of them was tuned on
ROUTINGS = 8
SMOKE = ((12, 1.0), (18, 3.0), (12, 1.0))    # (steps of 10 s, multiple of the base rate)


class Job(NamedTuple):
    """One run of the tuning."""
    arm: str
    setting: tuple[float, ...]
    sigma: float
    shape: str
    seed: int


def tuning_jobs(plant: queue_twin.service_plant.Plant) -> list[Job]:
    demands = list(itertools.product(SIGMAS, queue_twin.workloads.all_shapes(), TUNING_SEEDS))
    return [Job(arm, tuple(setting), *demand) for arm in seven_arms.ARMS
            for setting in seven_arms.candidates(arm, plant) for demand in demands]


def written(setting: Sequence[float]) -> str:
    return " ".join(f"{x:g}" for x in setting)


def numbers_of(setting: str) -> list[float]:
    return [float(x) for x in setting.split()]


def tried(job: Job) -> dict:
    rates = queue_twin.demand(job.shape, job.sigma, job.seed, PLANT, seven_arms.DEMAND)
    found = queue_twin.run(seven_arms.in_twin(job.arm, job.setting, PLANT), PLANT, rates, job.seed, seven_arms.KAPPA)
    return {**job._asdict(), "setting": written(job.setting),
            **{k: found[k] for k in ("J", "cost", "late", "requests")}}


def choose(rows: pd.DataFrame) -> dict[str, dict[str, list[float]]]:
    """{volatility: {arm: its setting}}: the lowest mean J; of equals the one that was tried first."""
    out: dict[str, dict[str, list[float]]] = {}
    for (sigma, arm), group in rows.groupby(["sigma", "arm"], sort=False):
        by = group.groupby("setting", sort=False)["J"].agg(["mean", "size"])
        if by["size"].nunique() != 1:
            raise ValueError(f"runs of {arm} at {sigma} are missing")
        out.setdefault(f"{sigma:g}", {})[arm] = numbers_of(by["mean"].idxmin())
    return out


def plan(name: str, settings: Mapping, copies: int, rng: np.random.Generator) -> dict:
    cells = list(itertools.product(SIGMAS, queue_twin.workloads.all_shapes())) * copies
    orders = seven_arms.ORDERS
    rows = np.concatenate([rng.permutation(len(orders)) for _ in range(len(cells) // len(orders) + 1)])
    seeds = rng.choice(np.arange(*SEEDS, 997), size=len(cells), replace=False)
    schedules = [{"number": n, "shape": shape, "sigma": sigma, "seed": int(seed), "order": list(orders[row])}
                 for n, ((sigma, shape), row, seed) in enumerate(zip(cells, rows, seeds))]
    return {"design": name, "kappa": seven_arms.KAPPA, "demand": seven_arms.DEMAND,
            "seconds": queue_twin.STEPS * queue_twin.DT_S, "settings": settings, "schedules": schedules}


def demand(schedule: Mapping) -> dict:
    """A schedule's demand as h11_run.run takes it."""
    rates = queue_twin.demand(schedule["shape"], schedule["sigma"], schedule["seed"], PLANT, seven_arms.DEMAND)
    return {"rates": rates.tolist(), **{k: schedule[k] for k in ("shape", "sigma", "seed")}}


def smoke_demand() -> dict:
    """Seven minutes that make every autoscaler move. No measurement."""
    base = seven_arms.DEMAND * queue_twin.workloads.base_rps(PLANT)
    rates = [round(base * m, 4) for n, m in SMOKE for _ in range(n)]
    return {"rates": rates, "shape": "smoke", "sigma": 0.0, "seed": 0}


def expected(schedule: Mapping, arm: str, setting: Sequence[float]) -> dict:
    rates = np.array(demand(schedule)["rates"])
    held = [queue_twin.run(seven_arms.in_twin(arm, tuple(setting), PLANT), PLANT, rates, seed, seven_arms.KAPPA)
            for seed in range(ROUTINGS)]
    forgot = step_twin.run(seven_arms.in_twin(arm, tuple(setting), PLANT), PLANT, rates, seven_arms.KAPPA)
    kept = ("J", "cost", "late", "attainment")
    return {"number": schedule["number"], "arm": arm, **{k: statistics.fmean(h[k] for h in held) for k in kept},
            "J_sd": statistics.stdev(h["J"] for h in held), **{f"{k}_forgets": forgot[k] for k in kept}}


def _expected(job: tuple) -> dict:
    return expected(*job)


def on_all_cores(work, jobs: Iterable) -> list[dict]:
    with multiprocessing.Pool() as pool:
        return pool.map(work, list(jobs), chunksize=4)


def predictions(of: Mapping) -> pd.DataFrame:
    jobs = [(s, arm, of["settings"][f"{s['sigma']:g}"][arm]) for s in of["schedules"] for arm in seven_arms.ARMS]
    return pd.DataFrame(on_all_cores(_expected, jobs))
