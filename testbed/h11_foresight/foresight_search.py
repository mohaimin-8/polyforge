"""Is the planner with foresight a good reference? (programme 2, a simulation)

foresight.py plans with the planners' picture of the service, and is judged in the twin. This program takes the
allocations that it chose on a demand and tries to better them in the twin itself. One decision after the other, and
blocks of several, get another number of pods or another size. A change that lowers J stays, until a pass over the run
gains almost nothing. The plan that comes out knows the demand, the twin and one draw of the pods. Then it is judged on
the draws on which H11's arms are judged. How little it gains says how near the reference is to the best that can be
done.

    python foresight_search.py search --plan ../h11/main_plan.json --out search.csv           (half an hour on 8 cores)
    python foresight_search.py report --rows search.csv --expected ../h11/main_expected.csv --out SEARCH.md
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Mapping, NamedTuple, Sequence

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import foresight as fs  # noqa: E402
from foresight import Pair, h11_plan, h11_score, queue_twin, seven_arms  # noqa: E402

SEED = 100                                      # the draw of the pods that the search sees; the arms are judged on 0-7
BLOCKS = ((4, 3), (1, 1), (10, 7))              # (decisions that change together, how far apart the blocks begin)
ENOUGH, MAX_PASSES = 1e-4, 6                    # a pass that gains less than this share of J is the last
REACH = {pair: frozenset(fs.reach(fs.PLANT, pair)) for pair in fs.pairs(fs.PLANT)}


class Found(NamedTuple):
    plan: list[Pair]
    J: float
    moves: int
    passes: int


class Scripted(queue_twin.Planner):
    """Does at every decision what was written down for it."""

    def __init__(self, plan: Sequence[Pair]) -> None:
        super().__init__("joint", True, seven_arms.REACH, 1.0, seven_arms.KAPPA)
        self.lines = iter(plan)

    def choose(self, plant: object, seen: object) -> tuple[Pair, dict]:
        return next(self.lines), {}


def cost(plan: Sequence[Pair], rates: np.ndarray, seeds: Sequence[int]) -> float:
    return statistics.fmean(queue_twin.run(Scripted(plan), fs.PLANT, rates, seed, seven_arms.KAPPA)["J"]
                            for seed in seeds)


def near(pair: Pair) -> list[Pair]:
    """One pod more or fewer; or one CPU level up or down, with as many pods or with about as many cores."""
    (r, c), levels = pair, list(fs.PLANT.cpu_levels)
    k = levels.index(c)
    sizes = [levels[i] for i in (k - 1, k + 1) if 0 <= i < len(levels)]
    out = [(r + 1, c), (r - 1, c), *((n, size) for size in sizes for n in (max(1, round(r * c / size)), r))]
    return [q for q in dict.fromkeys(out) if q in REACH and q != pair]


def legal(plan: Sequence[Pair], start: int, stop: int) -> bool:
    """Whether a planner could go into the block of equal decisions from `start` to `stop`, and on from it."""
    before = plan[start - 1] if start else queue_twin.INITIAL
    return plan[start] in REACH[before] and (stop >= len(plan) or plan[stop] in REACH[plan[stop - 1]])


def one_pass(found: Found, rates: np.ndarray) -> Found:
    plan, best, moves, _ = found
    for length, apart in BLOCKS:
        for i in range(0, len(plan), apart):
            j = min(len(plan), i + length)
            for q in near(plan[i]):
                new = [*plan[:i], *[q] * (j - i), *plan[j:]]
                if legal(new, i, j) and (J := cost(new, rates, (SEED,))) < best - 1e-9:
                    plan, best, moves = new, J, moves + 1
    return Found(plan, best, moves, found.passes + 1)


def improve(plan: Sequence[Pair], rates: np.ndarray) -> Found:
    found = Found(list(plan), cost(plan, rates, (SEED,)), 0, 0)
    while found.passes < MAX_PASSES:
        before, found = found.J, one_pass(found, rates)
        if before - found.J < ENOUGH * before:
            break
    return found


def searched(job: tuple[Mapping, float]) -> dict:
    schedule, headroom = job
    planner, rates = fs.arm_for("foresight", schedule, headroom)
    first = planner.anew()
    queue_twin.run(first, fs.PLANT, rates, SEED, seven_arms.KAPPA)
    found, draws = improve([d["next"] for d in first.log], rates), range(h11_plan.ROUTINGS)
    J = statistics.fmean(queue_twin.run(planner.anew(), fs.PLANT, rates, seed, seven_arms.KAPPA)["J"]
                         for seed in draws)
    return {**{k: schedule[k] for k in ("number", "shape", "sigma")}, "J": J,
            "J_searched": cost(found.plan, rates, draws), "moves": found.moves, "passes": found.passes}


def gain_of(rows: pd.DataFrame) -> pd.Series:
    return 1.0 - rows["J_searched"] / rows["J"]


def arm_rows(rows: pd.DataFrame, arms: pd.DataFrame) -> list[str]:
    """What H11's arms cost more than the better plans, by the same draws of the pods."""
    better = rows.assign(arm="searched", J=rows["J_searched"])[["number", "arm", "J"]]
    of = pd.concat([arms[["number", "arm", "J"]], better, rows.assign(arm="foresight")[["number", "arm", "J"]]],
                   ignore_index=True)
    out = ["| arm | mean J (USD) | more than the better plans | 95% interval |", "|---|---:|---:|---|"]
    for arm, label in (("foresight", fs.LABELS["foresight"]), *seven_arms.LABELS.items()):
        found = h11_score.contrast(of, arm, "searched")
        out.append(f"| {label} | {of.loc[of['arm'] == arm, 'J'].mean():.4f} | {h11_score.percent(found['mean'])} | "
                   f"{h11_score.percent(found['low'])} to {h11_score.percent(found['high'])} |")
    return out


def report(rows: pd.DataFrame, arms: pd.DataFrame, where: str) -> str:
    gain = gain_of(rows)
    out = ["# Is the planner with foresight a good reference?", "",
           f"Generated by `testbed/h11_foresight/foresight_search.py`, a simulation on {where}. A search in the twin "
           "itself tried to better the plans of the planner that knows every rate to come, decision by decision and in "
           f"blocks. It lowered their cost by {100 * (1 - np.exp(np.log1p(-gain).mean())):.1f}% on average "
           f"({100 * gain.min():.1f}% to {100 * gain.max():.1f}%). The least possible cost is at most that of the "
           "plans it found. So the planner with foresight is no bound: every arm is at least this far from the best:",
           "", *arm_rows(rows, arms), "",
           "Ratios are geometric means over the schedules. The search saw one draw of the pods; the costs are means "
           "over the draws on which the arms are judged.", "",
           "| schedule | shape | volatility | J, planner with foresight | J, after the search | gain | changes | "
           "passes |", "|---:|---|---:|---:|---:|---:|---:|---:|"]
    for row, g in zip(rows.itertuples(), gain):
        out.append(f"| {row.number} | {row.shape} | {row.sigma:g} | {row.J:.4f} | {row.J_searched:.4f} | "
                   f"{100 * g:.1f}% | {row.moves} | {row.passes} |")
    return "\n".join([*out, ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="what", required=True)
    one, two = sub.add_parser("search"), sub.add_parser("report")
    one.add_argument("--plan", type=Path, required=True)
    one.add_argument("--settings", type=Path, default=HERE / "settings.json")
    two.add_argument("--rows", type=Path, required=True)
    two.add_argument("--expected", type=Path, required=True)
    for each in (one, two):
        each.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.what == "search":
        plan, chosen = (json.loads(p.read_text(encoding="utf-8")) for p in (args.plan, args.settings))
        jobs = [(s, chosen[f"{s['sigma']:g}"]["foresight"][0]) for s in plan["schedules"]]
        rows = pd.DataFrame(h11_plan.on_all_cores(searched, jobs))
        rows.to_csv(args.out, index=False, float_format="%.8g", lineterminator="\n")
        print(f"{len(rows)} schedules, mean gain {gain_of(rows).mean():.1%}")
        return 0
    rows = pd.read_csv(args.rows)
    text = report(rows, pd.read_csv(args.expected), f"the {len(rows)} schedules of H11")
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
