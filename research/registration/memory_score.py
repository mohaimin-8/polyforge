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
REFERENCES = (campaign.STATIC, "joint_memory")      # H9's readings set every arm against joint; these come beside them


def power(values: np.ndarray, n: int, alpha: float) -> float:
    """Of the one-sided t test on `n` workloads, if mean and spread are those of `values`."""
    shift = float(np.mean(values) / np.std(values, ddof=1)) * math.sqrt(n)
    return float(stats.nct.sf(stats.t.ppf(1.0 - alpha, n - 1), n - 1, shift))


def weakest_power(test: dict, runs: pd.DataFrame, n: int, alpha: float) -> float:
    """The smallest power among the sums of a test."""
    needed = sorted({(setting, arm) for c in test["contrasts"] for setting, arms in c.items() for arm in arms})
    at = h9.per_workload(runs, test["measure"])[needed].dropna()
    return min(power(h9.value_of(c, at).to_numpy(), n, alpha) for c in test["contrasts"])


def against(runs: pd.DataFrame, reference: str) -> pd.DataFrame:
    """Per setting and controller: J(arm) minus J(reference) over the workloads, with WP9's bootstrap interval."""
    out = []
    for setting, of in runs.groupby("setting", sort=False):
        by = of.pivot(index="workload", columns="arm", values="J")
        for arm in (a for a in tables.LABEL if a in by and a not in (reference, campaign.STATIC)):
            apart, base = by[arm] - by[reference], by[reference].mean()
            low, high = tables.protocol.bootstrap_ci(apart.to_numpy())
            out.append({"setting": setting, "arm": arm, "base": base, "apart": apart.mean(), "low": low, "high": high,
                        "percent": 100 * apart.mean() / base, "worse": int((apart > 0).sum()),
                        "workloads": len(apart)})
    return pd.DataFrame(out)


def against_table(by: pd.DataFrame, reference: str) -> list[str]:
    name = tables.LABEL[reference]
    L = [f"| setting | arm | J({name}) | J(arm) − J({name}) | 95% CI | in % | arm worse |",
         "|---|---|---:|---:|---|---:|---:|"]
    L += [f"| {r.setting} | {tables.LABEL[r.arm]} | {r.base:.4f} | {r.apart:+.4f} | [{r.low:+.4f}, {r.high:+.4f}] | "
          f"{r.percent:+.1f}% | {r.worse} of {r.workloads} |" for r in by.itertuples()]
    return [*L, ""]


def index_of(runs: pd.DataFrame, arm: str) -> list[str]:
    """H9's table of the interaction index, for the decisions of another joint planner."""
    own = runs[runs.arm == arm].assign(arm="joint", condition=lambda rows: rows.setting)
    return [f"The same for the decisions of `{tables.LABEL[arm]}`, in its own model:", "",
            *tables.index_table(tables.index_use(own))]


def readings(runs: pd.DataFrame) -> list[str]:
    """H9's readings of the controllers; the index of the joint planner that remembers; every controller against
    that planner and against the best fixed plan."""
    done = h9.complete(runs)
    out = h9.readings(runs[runs.arm != campaign.STATIC])
    for arm in campaign.INDEXED:
        out += index_of(done, arm)
    for reference in REFERENCES:
        out += [f"Every controller against `{tables.LABEL[reference]}`:", "",
                *against_table(against(done, reference), reference)]
    return out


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
