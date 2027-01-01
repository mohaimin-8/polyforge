"""How often the sight of the waiting requests changed a decision of H11's planners (programme 2; no test).

H11d found no gain for the planner that knows how many requests are in the service over the one that does not, and the
twin had expected 7.2%. This asks the campaign's records why. Every live decision of the two planners was logged with
all that the planner knew. Here each is made again from the log: as it was, which has to give the same decision; by the
planner with the sight, as the requests were and as if none had waited; and by the planner without. The sight can only
be worth something where the second and the third differ.

The twin that holds every request (testbed/h11/queue_twin.py) is asked the same about the same demands, a run per
schedule and planner.

    python sight.py --plan ../h11/main_plan.json --runs ../h11/main/runs --out SIGHT.md
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
H11 = HERE.parent / "h11"
sys.path[:0] = [str(H11)]
import h11_plan  # noqa: E402
import seven_arms  # noqa: E402
from queue_twin import outlook, run  # noqa: E402

PLANT = h11_plan.PLANT
ASKED = ("joint", "forgets")
COLUMNS = {"too_many": "found more waiting than can be answered in time", "turned": "the sight changes",
           "apart": "the two planners would make differently"}


def chosen(seen: outlook.Seen, remembers: bool) -> tuple[int, float]:
    """(pods, cores per pod) that the joint planner picks, with the sight of what waits or without."""
    return tuple(outlook.decide(PLANT, seen, seven_arms.REACH, "joint", remembers, seven_arms.KAPPA)[0])


def asked(arm: str, decision: Mapping) -> dict:
    """One logged decision made again. One that does not come out as it was logged is an error of this program."""
    seen = outlook.Seen(**{k: decision[k] for k in outlook.Seen._fields})
    sees, blind, forgets = chosen(seen, True), chosen(seen._replace(waiting=0.0), True), chosen(seen, False)
    if tuple(decision["next"]) != (sees if seven_arms.PLANNERS[arm].remembers else forgets):
        raise ValueError(f"a decision of {arm} does not follow from its log: {decision}")
    wait_s = seen.waiting / outlook.capacity(PLANT, max(1, seen.ready), seen.cpu)
    return {"waiting": seen.waiting, "too_many": wait_s > PLANT.slo_s, "turned": sees != blind,
            "apart": sees != forgets}


def rows_of(schedule: Mapping, arm: str, decisions: Iterable[Mapping]) -> list[dict]:
    about = {"number": schedule["number"], "sigma": schedule["sigma"], "arm": arm}
    return [{**about, **asked(arm, d)} for d in decisions]


def live(plan: Mapping, runs: Path) -> pd.DataFrame:
    """Every decision of the two planners in the campaign's records."""
    out = []
    for schedule in plan["schedules"]:
        for arm in ASKED:
            with gzip.open(runs / str(schedule["number"]) / f"{arm}.json.gz", "rt", encoding="utf-8") as f:
                logged = json.load(f)["planner"]["decisions"]
            out += rows_of(schedule, arm, (d for d in logged if d["event"] == "decision"))
    return pd.DataFrame(out)


def in_twin(job: tuple[Mapping, str, Sequence[float]]) -> list[dict]:
    """The same for one run of the twin, with the first of its random ways to the pods."""
    schedule, arm, setting = job
    planner = seven_arms.in_twin(arm, tuple(setting), PLANT)
    run(planner, PLANT, np.array(h11_plan.demand(schedule)["rates"]), 0, seven_arms.KAPPA)
    return rows_of(schedule, arm, planner.log)


def expected(plan: Mapping, processes: int | None) -> pd.DataFrame:
    jobs = [(s, arm, plan["settings"][f"{s['sigma']:g}"][arm]) for s in plan["schedules"] for arm in ASKED]
    with ProcessPoolExecutor(processes) as pool:
        return pd.DataFrame([row for rows in pool.map(in_twin, jobs, chunksize=4) for row in rows])


def table(by: Mapping[str, pd.DataFrame]) -> list[str]:
    L = ["| | planner | volatility | decisions | " + " | ".join(COLUMNS.values())
         + " | requests in the service: median | 99th percentile |", "|---|---|---:|" + "---:|" * (len(COLUMNS) + 3)]
    for where, rows in by.items():
        for arm in ASKED:
            own = rows[rows.arm == arm]
            for name, of in (*((f"{s:g}", g) for s, g in own.groupby("sigma")), ("all", own)):
                shares = " | ".join(f"{100 * of[c].mean():.1f}%" for c in COLUMNS)
                L.append(f"| {where} | {seven_arms.LABELS[arm]} | {name} | {len(of):,} | {shares} | "
                         f"{of.waiting.median():.0f} | {of.waiting.quantile(0.99):.0f} |")
    return [*L, ""]


def untouched(rows: pd.DataFrame) -> tuple[int, int]:
    """(runs in which the sight would have changed nothing at all, runs)."""
    none = ~rows.groupby(["arm", "number"]).turned.any()
    return int(none.sum()), len(none)


def gone_next(rows: pd.DataFrame) -> pd.Series:
    """For every decision that found too many waiting and was not its run's last: whether the next one did not."""
    then = rows.groupby(["arm", "number"]).too_many.shift(-1)
    return then[rows.too_many & then.notna()].eq(False)


def report(by: Mapping[str, pd.DataFrame]) -> str:
    seen, (left_alone, runs) = by["live"], untouched(by["live"])
    crowded, tail = seen[seen.too_many], {k: rows.waiting.quantile(0.99) for k, rows in by.items()}
    return "\n".join([
        "# How often the sight of the waiting requests changed a decision in H11", "",
        "Written by `testbed/h11_recount/sight.py` from the campaign's records. Nothing is tested here: it was asked "
        "after the score, to understand H11d.", "",
        f"All {len(seen):,} live decisions of the two joint planners were made again from their logs, and every one "
        "came out as it was logged. Each was then made once more as if no request had waited. **The sight of the "
        f"waiting requests changes {100 * seen.turned.mean():.1f}% of them**, and not one in {left_alone} of the "
        f"{runs} runs.", "",
        "Two reasons can be read from the records:", "",
        f"- there is seldom a line: {100 * seen.too_many.mean():.1f}% of the decisions found more requests waiting "
        "than can be answered in time;",
        "- and where there is one, it is mostly worked off without the planner: "
        f"{100 * gone_next(seen).mean():.0f}% of these lines were short again at the next decision, 30 s later, and "
        f"the sight changes {100 * crowded.turned.mean():.0f}% of the decisions that met one. A request needs 40 ms "
        "of a core.", "",
        "The twin had expected the planner without the sight to cost 7.2% more. In it the sight changes "
        f"{100 * by['twin'].turned.mean():.1f}% of the decisions, and the longest lines are longer: one decision in a "
        f"hundred finds more than {tail['twin']:.0f} requests in the service, live more than {tail['live']:.0f}.", "",
        *table(by),
        "A planner without the sight differs in two more things, which the last share includes: it judges by the "
        "service's steady state, and it takes every pod for ready. Too many wait when the pods that serve need longer "
        f"for them than the {PLANT.slo_s:.3f} s in which an answer is on time.", ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("plan", "runs", "out"):
        ap.add_argument(f"--{name}", type=Path, required=True)
    ap.add_argument("--processes", type=int)
    args = ap.parse_args(argv)
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    by = {"live": live(plan, args.runs), "twin": expected(plan, args.processes)}
    args.out.write_text(report(by), encoding="utf-8", newline="\n")
    print(f"{args.out.name}: {', '.join(f'{k} {100 * v.turned.mean():.2f}% of {len(v):,}' for k, v in by.items())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
