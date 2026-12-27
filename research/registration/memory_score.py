"""PROTOCOL_MEMORY.md (H10): the tests memory_design.json fixes, on memory/runs.csv.gz -> memory/SCORE.md.

The tests are made and decided as H9's (load_score.py): one-sided t tests over the workloads of weighted sums of the
arms' values, a claim that needs several sums standing on the weakest of them, Holm's correction over every test the
design lists. The arm `static` is the best fixed plan in hindsight. The tables under the tests test nothing.

Before the protocol, `--explored` applies the same tests to the runs on WP9's held-out workloads, which have been
looked at, and says what power they would have on the design's number of new ones -> EXPLORED.md beside those runs.

    python memory_score.py
    python memory_score.py --explored memory/explored
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis")]
import load_score as h9  # noqa: E402
import memory_campaign as campaign  # noqa: E402

tables = h9.tables
REMEMBERING = {arm: f"{tables.LABEL[base]}, remembering" for arm, base in campaign.memory_planner.ARMS.items()}
MISTAKEN = {campaign.memory_planner.believing(arm, speed): f"{label}, servers believed {speed:g}x as fast"
            for arm, label in REMEMBERING.items() for speed in campaign.memory_planner.BELIEFS}
tables.LABEL = {**tables.LABEL, **REMEMBERING, **MISTAKEN, campaign.STATIC: "best fixed plan"}   # H9's tables use it
SCORE, EXPLORED = "SCORE.md", "EXPLORED.md"


def power(values: np.ndarray, n: int, alpha: float) -> float:
    """Of the one-sided t test on `n` workloads, if mean and spread are those of `values`."""
    shift = float(np.mean(values) / np.std(values, ddof=1)) * math.sqrt(n)
    return float(stats.nct.sf(stats.t.ppf(1.0 - alpha, n - 1), n - 1, shift))


def weakest_power(test: dict, runs: pd.DataFrame, n: int, alpha: float) -> float:
    """The smallest power among the sums of a test."""
    needed = sorted({(setting, arm) for c in test["contrasts"] for setting, arms in c.items() for arm in arms})
    at = h9.per_workload(runs, test["measure"])[needed].dropna()
    return min(power(h9.value_of(c, at).to_numpy(), n, alpha) for c in test["contrasts"])


def against_fixed(runs: pd.DataFrame) -> pd.DataFrame:
    """Per setting and arm: J(arm) minus J(best fixed plan) over the workloads, with WP9's bootstrap interval."""
    out = []
    for setting, of in runs.groupby("setting", sort=False):
        by = of.pivot(index="workload", columns="arm", values="J")
        fixed = by[campaign.STATIC]
        for arm in (a for a in tables.LABEL if a in by and a != campaign.STATIC):
            apart = by[arm] - fixed
            low, high = tables.protocol.bootstrap_ci(apart.to_numpy())
            out.append({"setting": setting, "arm": arm, "fixed": fixed.mean(), "apart": apart.mean(), "low": low,
                        "high": high, "percent": 100 * apart.mean() / fixed.mean(), "worse": int((apart > 0).sum()),
                        "workloads": len(apart)})
    return pd.DataFrame(out)


def fixed_table(by: pd.DataFrame) -> list[str]:
    L = ["| setting | arm | J(best fixed plan) | J(arm) − J(best fixed plan) | 95% CI | in % | arm worse |",
         "|---|---|---:|---:|---|---:|---:|"]
    L += [f"| {r.setting} | {tables.LABEL[r.arm]} | {r.fixed:.4f} | {r.apart:+.4f} | [{r.low:+.4f}, {r.high:+.4f}] | "
          f"{r.percent:+.1f}% | {r.worse} of {r.workloads} |" for r in by.itertuples()]
    return [*L, ""]


def readings(runs: pd.DataFrame) -> list[str]:
    """H9's readings of the controllers, and every controller against the best fixed plan."""
    return [*h9.readings(runs[runs.arm != campaign.STATIC]),
            "Every arm against the best fixed plan in hindsight:", "", *fixed_table(against_fixed(h9.complete(runs)))]


def opening(runs: pd.DataFrame) -> str:
    return f"{len(runs):,} runs, {int((runs.error != '').sum())} failed."


def report(runs: pd.DataFrame, design: dict, draw: dict) -> str:
    return "\n".join([
        "# H10: programme 2's comparison on a plant that remembers", "",
        "Written by `research/registration/memory_score.py` from `memory/runs.csv.gz`. The protocol is "
        "`research/registration/PROTOCOL_MEMORY.md`; this file only applies it.", "",
        f"Seeds: drand round {draw['round']:,}, due {draw['round_due_utc']}, the first at least half an hour after "
        f"the protocol was public ({draw['t0']}, commit `{draw['commit'][:7]}`). {opening(runs)}", "",
        "## Tests", "", f"One-sided t tests over the workloads, Holm's correction over the {len(design['tests'])}, "
        f"alpha {design['alpha']:g}. The claims are the protocol's.", "",
        *h9.test_table(h9.score(runs, design)), *readings(runs)])


def explored(runs: pd.DataFrame, design: dict) -> str:
    n, strictest = int(design["workloads"]), design["alpha"] / len(design["tests"])
    powers = [f"| {name} | {weakest_power(test, runs, n, strictest):.2f} |"
              for name, test in design["tests"].items()]
    return "\n".join([
        "# H10 before its protocol: the same tests on workloads that have been looked at", "",
        "Written by `research/registration/memory_score.py --explored`. The runs are those of the design's arms on "
        "WP9's 120 held-out workloads with WP9's own demand, on the plant with memory. They can suggest, not "
        f"confirm. {opening(runs)}", "",
        *h9.test_table(h9.score(runs, design)),
        f"The power on {n} workloads if mean and spread are those seen here, at Holm's strictest threshold "
        f"({strictest:.4f}); for a claim with several sums the smallest:", "",
        "| # | power |", "|---|---:|", *powers, "", *readings(runs)])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--explored", type=Path, help="the folder of the runs made before the protocol")
    args = ap.parse_args(argv)
    design = campaign.load_design()
    if args.explored:
        out, runs, jobs = args.explored, h9.read_runs(args.explored), campaign.explored_jobs(design)
        h9.check_coverage(runs, jobs)
        (out / EXPLORED).write_text(explored(runs, design), encoding="utf-8", newline="\n")
        return 0
    draw = campaign.h9.small_draw.load(campaign.PROTOCOL, campaign.DRAW)
    runs, master = h9.read_runs(campaign.OUT), draw["master_seed"]
    workloads = campaign.draw_workloads(master, int(design["workloads"]))
    h9.check_coverage(runs, campaign.h9.jobs(master, design, workloads))
    (campaign.OUT / SCORE).write_text(report(runs, design, draw), encoding="utf-8", newline="\n")
    for name, r in h9.score(runs, design).items():
        print(f"{name}: {'supported' if r['supported'] else 'not supported'}, {r['claim']}: mean {r['mean']:+.4f}, "
              f"Holm p {r['p_holm']:.2g}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
