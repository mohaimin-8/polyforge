"""What would it be worth on H11's service to know the demand to come? (programme 2, a simulation, no live run)

H11 compares seven arms, and none of them predicts anything. This program puts two more beside them, in the twin that
holds every request (testbed/h11/queue_twin.py). Both are the joint planner: they decide at the same moments, reach the
same allocations, pay the same prices and are carried out in the same way. But they know something of what comes:

  foresight   every request rate of the whole run. No controller that plans with this model can know more;
  forecast    the best forecast that anybody could make: the shape of the demand over the whole run and the law of its
              noise, and at every decision all the rates so far. Until its next decision it counts with the mean of
              what can come after them, and beyond that with the shape.

What the joint planner costs more than the second is all that a predictive autoscaler could save it. The rest of its
distance to the first is noise that nobody can foresee.

How they plan: outlook.py's picture of the service (a line that grows and shrinks in steps of 5 s, new pods that serve
10 s later) is stepped through the whole run. Going back from the end, the price of every allocation from every
decision to the end follows for every length of the line (LINES). At run time they read the line that is there, as the
joint planner does, and take the cheapest. A pod that is taken away loses what it holds.

What an operator can choose about them is a headroom, as for the other planners, and it is chosen as theirs is: on
H11's 48 tuning demands per volatility, by the lowest mean J.

    python foresight.py tune --out tuning.csv.gz --settings settings.json
    python foresight.py compare --plan ../h11/main_plan.json --expected ../h11/main_expected.csv --out FORESIGHT.md
"""

from __future__ import annotations

import argparse
import copy
import itertools
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np
import pandas as pd
from scipy.special import erf

HERE = Path(__file__).resolve().parent
if str(HERE.parent / "h11") not in sys.path:
    sys.path.insert(0, str(HERE.parent / "h11"))

import h11_plan  # noqa: E402
import h11_score  # noqa: E402
import queue_twin  # noqa: E402
import seven_arms  # noqa: E402
from queue_twin import lattice, outlook, service_plant, twin, workloads  # noqa: E402

PLANT = h11_plan.PLANT
LABELS = {"foresight": "joint, knows the demand to come", "forecast": "joint, best possible forecast"}
LINES = np.concatenate([np.arange(0, 20), np.arange(20, 100, 4), np.arange(100, 401, 20)]).astype(float)
SUBS = round(queue_twin.DT_S / outlook.SUB_S)
FIRST, EVERY = round(queue_twin.FIRST_S / queue_twin.DT_S), round(lattice.PLAN_S / queue_twin.DT_S)
Pair = tuple[int, float]
Move = tuple[int, int, float]                       # pods that serve in the first step, pods, cores per pod
Table = dict[Move, np.ndarray]                      # the price from a decision to the end, for every line in LINES
Ends = dict[Pair, np.ndarray]                       # the same, from the next decision on


def pairs(plant: service_plant.Plant) -> list[Pair]:
    return [(r, c) for c in plant.cpu_levels for r in range(lattice.RMIN, lattice.RMAX + 1)
            if lattice.fits(r, c, plant.node_cpu)]


def decisions(steps: int) -> list[tuple[int, int]]:
    """The steps from each decision to the next."""
    return [(k, min(k + EVERY, steps)) for k in range(FIRST, steps, EVERY)]


def late_shares(plant: service_plant.Plant, rate: float, r: int, c: float, waits: np.ndarray) -> np.ndarray:
    """outlook.late_share for many waits at once."""
    total = plant.efficiency_total([c] * r)
    rho = min(rate / outlook.capacity(plant, r, c), service_plant.SATURATION_RHO)
    mean = plant.unloaded_s(c, total) * service_plant.congestion(rho, plant.congestion_exponent)
    tail = max(1.0, plant.tail_f0 * (1.0 - rho) ** (-plant.tail_b))
    z = service_plant.Z95
    sigma = z - math.sqrt(max(0.0, z * z - 2.0 * math.log(tail)))
    left = plant.slo_s - waits
    if sigma <= 0:
        return np.where(left >= mean, 0.0, 1.0)
    at = (np.log(np.maximum(left, 1e-300)) - math.log(mean) + 0.5 * sigma * sigma) / (sigma * math.sqrt(2.0))
    return np.where(left > 0, 0.5 * (1.0 - erf(at)), 1.0)


def passed(plant: service_plant.Plant, rates: Sequence[float], first: int, r: int, c: float,
           lines: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The late requests of one decision's time and the line at its end, for many lines at its start. In the first
    step only `first` of the r pods serve."""
    late = np.zeros_like(lines)
    for step, rate in enumerate(rates):
        pods = first if step == 0 else r
        mu = outlook.capacity(plant, pods, c)
        for _ in range(SUBS):
            then = np.maximum(0.0, lines + (rate - mu) * outlook.SUB_S)
            late = late + rate * outlook.SUB_S * late_shares(plant, rate, pods, c, 0.5 * (lines + then) / mu)
            lines = then
    return late, lines


def reach(plant: service_plant.Plant, now: Pair) -> list[Pair]:
    """Where a planner can go from here: any number of pods, one CPU level up or down."""
    rs, cs = lattice.box(plant, *now, seven_arms.REACH)
    return [(r, c) for r in rs for c in cs if lattice.fits(r, c, plant.node_cpu)]


def move(now: Pair, then: Pair) -> Move:
    return min(now[0], then[0]), *then


def table_of(plant: service_plant.Plant, rates: Sequence[float], ends: Ends, moves: Sequence[Move],
             kappa: float) -> Table:
    """The price of each move when `rates` come until the next decision."""
    out: Table = {}
    for first, r, c in moves:
        cores = r * c * len(rates) * queue_twin.DT_S / 3600.0 * plant.price_core_hr
        late, line = passed(plant, rates, first, r, c, LINES)
        out[(first, r, c)] = cores + kappa * late + np.interp(line, LINES, ends[(r, c)])
    return out


def price(table: Table, now: Pair, then: Pair, lines: np.ndarray, kappa: float) -> np.ndarray:
    """From a decision to the end of the run, when it goes from `now` to `then`: pods that are taken away lose what
    they hold, their share of the line."""
    kept = min(1.0, then[0] / now[0])
    return kappa * (1.0 - kept) * lines + np.interp(kept * lines, LINES, table[move(now, then)])


def backwards(plant: service_plant.Plant, rates: np.ndarray, kappa: float) -> list[tuple[Table, Ends]]:
    """Per decision the price of every move, and the prices from the next decision on. What waits at the end of the
    run is late."""
    moves = [(first, r, c) for r, c in pairs(plant) for first in range(1, r + 1)]
    ends, out = {pair: kappa * LINES for pair in pairs(plant)}, []
    for start, stop in reversed(decisions(len(rates))):
        table = table_of(plant, rates[start:stop], ends, moves, kappa)
        out.append((table, ends))
        ends = {now: np.min([price(table, now, then, LINES, kappa) for then in reach(plant, now)], axis=0)
                for now in pairs(plant)}
    return out[::-1]


def forecast(level: np.ndarray, last: float, start: int, stop: int, sigma: float) -> np.ndarray:
    """The mean of the rates in the steps from `start` to `stop`, after `last` in the step before. workloads.noisy: the
    logarithm of rate / level is x - sigma^2 / 2, and x is a normal AR(1) process with standard deviation sigma."""
    if last <= 0 or level[start - 1] <= 0:
        return level[start:stop]
    x = math.log(last / level[start - 1]) + 0.5 * sigma * sigma
    fades = workloads.AR ** np.arange(1, stop - start + 1)
    return level[start:stop] * np.exp(fades * x - 0.5 * (sigma * fades) ** 2)


class Foresight(queue_twin.Planner):
    """The joint planner, but it knows every rate to come."""

    def __init__(self, plant: service_plant.Plant, rates: np.ndarray, headroom: float,
                 kappa: float = seven_arms.KAPPA) -> None:
        super().__init__("joint", True, seven_arms.REACH, headroom, kappa)
        self.ahead, self.now = backwards(plant, np.asarray(rates) * headroom, kappa), 0.0

    def anew(self) -> Foresight:
        """The same planner before its first decision: going backwards takes longer than a run."""
        out = copy.copy(self)
        out.cpu, out.log = None, []
        return out

    def act(self, cl: twin.Cluster, view: queue_twin.View, plant: service_plant.Plant) -> None:
        self.now = view.now
        super().act(cl, view, plant)

    def table(self, plant: service_plant.Plant, at: int, now: Pair) -> Table:
        return self.ahead[at][0]

    def choose(self, plant: service_plant.Plant, seen: outlook.Seen) -> tuple[Pair, dict]:
        at, now = round((self.now - queue_twin.FIRST_S) / lattice.PLAN_S), (seen.replicas, seen.cpu)
        table, line = self.table(plant, at, now), np.array([float(seen.waiting)])
        cost = {then: float(price(table, now, then, line, self.kappa)[0]) for then in reach(plant, now)}
        return min(cost, key=lambda p: (cost[p], p != now, p[0] * p[1])), {}


class BestForecast(Foresight):
    """The joint planner with the best forecast that anybody could make. Of `rates` it reads only the past."""

    def __init__(self, plant: service_plant.Plant, rates: np.ndarray, level: np.ndarray, sigma: float,
                 headroom: float, kappa: float = seven_arms.KAPPA) -> None:
        super().__init__(plant, level, headroom, kappa)
        self.rates, self.level, self.sigma, self.spans = rates, level, sigma, decisions(len(level))

    def table(self, plant: service_plant.Plant, at: int, now: Pair) -> Table:
        start, stop = self.spans[at]
        comes = self.headroom * forecast(self.level, float(self.rates[start - 1]), start, stop, self.sigma)
        return table_of(plant, comes, self.ahead[at][1], [move(now, then) for then in reach(plant, now)], self.kappa)


def arm_for(arm: str, demand: Mapping, headroom: float) -> tuple[Foresight, np.ndarray]:
    """The planner for one demand, and the demand."""
    rates = queue_twin.demand(demand["shape"], demand["sigma"], demand["seed"], PLANT, seven_arms.DEMAND)
    if arm == "foresight":
        return Foresight(PLANT, rates, headroom), rates
    level = workloads.shape(demand["shape"], seven_arms.DEMAND * workloads.base_rps(PLANT), queue_twin.STEPS)
    return BestForecast(PLANT, rates, level, demand["sigma"], headroom), rates


def _tried(job: h11_plan.Job) -> dict:
    planner, rates = arm_for(job.arm, job._asdict(), job.setting[0])
    found = queue_twin.run(planner, PLANT, rates, job.seed, seven_arms.KAPPA)
    return {**job._asdict(), "setting": h11_plan.written(job.setting),
            **{k: found[k] for k in ("J", "cost", "late", "requests")}}


def tuning_jobs() -> list[h11_plan.Job]:
    """The demands on which H11's arms were tuned."""
    demands = list(itertools.product(h11_plan.SIGMAS, workloads.all_shapes(), h11_plan.TUNING_SEEDS))
    return [h11_plan.Job(arm, (h,), *demand) for arm in LABELS for demand in demands for h in seven_arms.HEADROOMS]


def expected(schedule: Mapping, arm: str, headroom: float, routings: int = h11_plan.ROUTINGS) -> dict:
    """What the twin says of this planner on one schedule, as h11_plan.expected says it of the other arms."""
    planner, rates = arm_for(arm, schedule, headroom)
    runs = [queue_twin.run(planner.anew(), PLANT, rates, seed, seven_arms.KAPPA) for seed in range(routings)]
    return {"number": schedule["number"], "arm": arm,
            **{k: statistics.fmean(run[k] for run in runs) for k in ("J", "cost", "late", "attainment")}}


def _expected(job: tuple) -> dict:
    return expected(*job)


def compared(plan: Mapping, others: pd.DataFrame, chosen: Mapping) -> pd.DataFrame:
    """One row per schedule and arm, these two planners among the arms."""
    jobs = [(s, arm, chosen[f"{s['sigma']:g}"][arm][0]) for s in plan["schedules"] for arm in LABELS]
    keep, of = ["number", "arm", "J", "cost", "late"], pd.DataFrame(plan["schedules"]).set_index("number")
    rows = pd.concat([pd.DataFrame(h11_plan.on_all_cores(_expected, jobs))[keep], others[keep]], ignore_index=True)
    return rows.assign(sigma=rows["number"].map(of["sigma"]), shape=rows["number"].map(of["shape"]))


def arm_rows(of: pd.DataFrame) -> list[str]:
    out = ["| arm | mean J (USD) | more than with the best forecast | 95% interval | more than with foresight | "
           "95% interval |", "|---|---:|---:|---|---:|---|"]
    for arm, label in (*LABELS.items(), *seven_arms.LABELS.items()):
        cells = []
        for reference in ("forecast", "foresight"):
            if arm in ("foresight", reference):
                cells += ["-", "-"]
                continue
            found = h11_score.contrast(of, arm, reference)
            cells += [h11_score.percent(found["mean"]),
                      f"{h11_score.percent(found['low'])} to {h11_score.percent(found['high'])}"]
        out.append(f"| {label} | {of.loc[of['arm'] == arm, 'J'].mean():.4f} | " + " | ".join(cells) + " |")
    return out


def part_rows(of: pd.DataFrame, arms: Sequence[str] = ("joint", "keda", "fixed")) -> list[str]:
    """How much more the arms cost than with each reference, for parts of the demands."""
    out = ["| demands | schedules | " + " | ".join(f"{seven_arms.LABELS[arm]}, over the {reference}"
                                                  for reference in ("forecast", "foresight") for arm in arms) + " |",
           "|---|" + "---:|" * (1 + 2 * len(arms))]
    for by, name in (("sigma", "volatility {:g}"), ("shape", "{}")):
        for value, g in of.groupby(by):
            cells = [h11_score.percent(float(h11_score.log_ratio(g, arm, reference).mean()))
                     for reference in ("forecast", "foresight") for arm in arms]
            out.append(f"| {name.format(value)} | {g['number'].nunique()} | " + " | ".join(cells) + " |")
    return out


def report(of: pd.DataFrame, chosen: Mapping, where: str) -> str:
    settings = "; ".join(f"{LABELS[arm]} " + ", ".join(f"{by[arm][0]:g} at volatility {s}" for s, by in chosen.items())
                         for arm in LABELS)
    return "\n".join([
        "# What it would be worth to know the demand to come", "",
        "Generated by `testbed/h11_foresight/foresight.py`: a simulation in the twin that holds every request, no live "
        f"run and no part of H11's tests. {where[:1].upper()}{where[1:]}. Two references stand beside H11's arms. Both "
        "are its joint planner. One is told every rate of the run before it begins. The other has the best forecast "
        "that anybody could make: the shape of the demand and the law of its noise, and all the rates so far. Their "
        f"headrooms are tuned as the other arms' settings are: {settings}.", "", *arm_rows(of), "",
        "Ratios are geometric means over the schedules. For parts of the demands:", "", *part_rows(of), ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    one, two = sub.add_parser("tune"), sub.add_parser("compare")
    one.add_argument("--settings", type=Path, required=True)
    two.add_argument("--settings", type=Path, default=HERE / "settings.json")
    two.add_argument("--plan", type=Path, required=True)
    two.add_argument("--expected", type=Path, required=True)
    for each in (one, two):
        each.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.cmd == "tune":
        rows = pd.DataFrame(h11_plan.on_all_cores(_tried, tuning_jobs()))
        rows.to_csv(args.out, index=False, compression={"method": "gzip", "mtime": 0}, lineterminator="\n")
        args.settings.write_text(json.dumps(h11_plan.choose(rows), indent=1) + "\n", encoding="utf-8", newline="\n")
        print(rows.pivot_table(index="setting", columns=["arm", "sigma"], values="J").to_string())
        return 0
    plan, chosen = (json.loads(p.read_text(encoding="utf-8")) for p in (args.plan, args.settings))
    where = f"the {len(plan['schedules'])} schedules of `{args.plan.name}`, {h11_plan.ROUTINGS} draws of the pods each"
    text = report(compared(plan, pd.read_csv(args.expected), chosen), chosen, where)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
