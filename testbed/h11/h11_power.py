"""How many schedules H11's campaign needs (programme 2).

The pilot has 18 schedules, live. Both twins have run 288 made-up ones, 16 of every shape at every volatility (`power/`:
the plan of a seed that no campaign uses, and what the twins said). A campaign is made up from both:

  live   = what the twin that holds every request says of a made-up schedule's seven runs, times how far the live runs
           of one of the pilot's schedules lay from that twin. The seven errors of one schedule stay together;
  belief = "as the pilot": the errors as they were, and each made-up campaign with a sample of its own of the pilot's
           schedules, for the pilot could have come out differently. "as the twin": the errors without their mean per
           arm, so that the twin's contrasts are the truth in every campaign.

Every made-up campaign is judged as h11_score.py judges the real one. The power of a claim is the share of campaigns
that support it.

    python h11_power.py --made power --pilot pilot --plan pilot_plan.json --out power/POWER.md
"""

from __future__ import annotations

import argparse
import itertools
import math
import multiprocessing
import sys
from pathlib import Path
from typing import Mapping, NamedTuple, Sequence

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import h11_score  # noqa: E402
import seven_arms  # noqa: E402

COPIES = (2, 3, 4, 5)
CAMPAIGNS, TWIN_CAMPAIGNS, TWIN_DRAWS = 4000, 200, 200
SEED = 20261228
BELIEFS = {"as the pilot": False, "as the twin": True}       # whether the errors lose their mean


class Known(NamedTuple):
    """Logarithms of J: (cell, made-up schedule, arm) of both twins, and (pilot's schedule, arm) of live less twin."""
    holds: np.ndarray
    forgets: np.ndarray
    errors: np.ndarray


def known(plan: Mapping, expected: pd.DataFrame, pilot: pd.DataFrame) -> Known:
    cells: dict[tuple, list[int]] = {}
    for s in plan["schedules"]:
        cells.setdefault((s["sigma"], s["shape"]), []).append(s["number"])
    of = {c: np.log(expected.pivot(index="number", columns="arm", values=c)[list(seven_arms.ARMS)])
          for c in ("J", "J_forgets")}
    live, twin, _ = h11_score.by_schedule(pilot)
    return Known(*(np.stack([table.loc[numbers].to_numpy() for numbers in cells.values()]) for table in of.values()),
                 np.log(live / twin))


def campaigns(k: Known, copies: int, count: int, centred: bool, rng: np.random.Generator) -> tuple[np.ndarray, ...]:
    """`count` made-up campaigns: the logarithms of J live and of both twins, (campaign, schedule, arm)."""
    cells, made, _ = k.holds.shape
    pick = np.argsort(rng.random((count, cells, made)), axis=2)[:, :, :copies]
    at = np.arange(cells)[None, :, None]
    holds, forgets = (table[at, pick].reshape(count, cells * copies, -1) for table in (k.holds, k.forgets))
    pilots = len(k.errors)
    could_be = np.tile(np.arange(pilots), (count, 1)) if centred else rng.integers(pilots, size=(count, pilots))
    drawn = could_be[np.arange(count)[:, None], rng.integers(pilots, size=(count, cells * copies))]
    errors = k.errors - k.errors.mean(axis=0) if centred else k.errors
    return holds + errors[drawn], holds, forgets


def p_values(live: np.ndarray) -> dict[str, np.ndarray]:
    """Each claim's p in each campaign: the formulas of h11_score.contrast and h11_score.equivalence."""
    column, n, out = seven_arms.ARMS.index, live.shape[1], {}
    for c in (*h11_score.CLAIMS, *h11_score.EQUAL):
        d = live[:, :, column(c.costs_more)] - live[:, :, column(c.than)]
        mean, se = d.mean(axis=1), d.std(axis=1, ddof=1) / math.sqrt(n)
        if c in h11_score.EQUAL:
            edge = math.log1p(h11_score.MARGIN)
            out[c.name] = np.maximum(stats.t.sf((mean + edge) / se, n - 1), stats.t.cdf((mean - edge) / se, n - 1))
        else:
            out[c.name] = stats.t.sf(mean / se, n - 1)
    return out


def power(k: Known, copies: int, centred: bool, count: int = CAMPAIGNS,
          twins: int = TWIN_CAMPAIGNS) -> dict[str, float]:
    rng = np.random.default_rng([SEED, copies, centred])
    p = p_values(campaigns(k, copies, count, centred, rng)[0])
    supported = [h11_score.holm({name: v[i] for name, v in p.items()}, list(p)) for i in range(count)]
    out = {name: float(np.mean([s[name] < h11_score.ALPHA for s in supported])) for name in p}
    three = [np.exp(x) for x in campaigns(k, copies, twins, centred, rng)]
    judged = [h11_score.twin_tests(*(x[i] for x in three), draws=TWIN_DRAWS) for i in range(twins)]
    return {**out, **{name: float(np.mean([j[name]["supported"] for j in judged])) for name in h11_score.TWIN_CLAIMS}}


def effects(k: Known, centred: bool) -> dict[str, float]:
    """The mean log ratio of every claim that a belief implies."""
    column = seven_arms.ARMS.index
    truth = k.holds.mean(axis=(0, 1)) + (0.0 if centred else k.errors.mean(axis=0))
    return {c.name: float(truth[column(c.costs_more)] - truth[column(c.than)])
            for c in (*h11_score.CLAIMS, *h11_score.EQUAL)}


def report(k: Known, found: Mapping[tuple[bool, int], Mapping[str, float]], count: int = CAMPAIGNS,
           twins: int = TWIN_CAMPAIGNS) -> str:
    names = [c.name for c in (*h11_score.CLAIMS, *h11_score.EQUAL)] + list(h11_score.TWIN_CLAIMS)
    cells, made, _ = k.holds.shape
    out = ["# How many schedules H11's campaign needs", "",
           f"Generated by `testbed/h11/h11_power.py`: {count} made-up campaigns per number ({twins} for H11i and "
           f"H11j, whose intervals need draws of their own), from {cells * made} schedules in the twins and the "
           f"errors of the {len(k.errors)} live ones. The numbers are the shares of campaigns that support a claim, "
           "all corrections applied as in the registered score. H11d and H11h ask two questions of one contrast."]
    for belief, centred in BELIEFS.items():
        true = effects(k, centred)
        out += ["", f"## If the truth is {belief} says", "", "| schedules | " + " | ".join(names) + " |",
                "|---:" * (len(names) + 1) + "|",
                "| the effect | " + " | ".join(h11_score.percent(true[n]) if n in true else "-" for n in names) + " |"]
        for copies in COPIES:
            out.append(f"| {cells * copies} | " + " | ".join(f"{found[centred, copies][n]:.2f}" for n in names) + " |")
    return "\n".join([*out, ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("made", "pilot", "plan", "out"):
        ap.add_argument(f"--{name}", type=Path, required=True)
    args = ap.parse_args(argv)
    pilot = h11_score.table(h11_score.read_json(args.plan), args.pilot / "runs",
                            pd.read_csv(args.pilot / "expected.csv"))
    k = known(h11_score.read_json(args.made / "plan.json"), pd.read_csv(args.made / "expected.csv"), pilot)
    asked = list(itertools.product(BELIEFS.values(), COPIES))
    with multiprocessing.Pool() as pool:
        found = pool.starmap(power, [(k, copies, centred) for centred, copies in asked])
    text = report(k, dict(zip(asked, found)))
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
