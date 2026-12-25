"""PROTOCOL_LOAD.md (H9): the tests load_design.json fixes, on load/runs.csv.gz -> load/SCORE.md.

A test names a measure (J, or the share of tenant-steps refused) and one or two contrasts. A contrast is one
weighted sum per workload of the arms' values, in one setting or in both, and its claim is that its mean over the
workloads is above zero, by a one-sided t test. "More than 2% worse" is J(arm) - 1.02 J(joint); "within 2%" has two
contrasts, one per side, and stands on the weaker one. Holm's correction runs over every test the design lists. A
workload in which a run failed is left out of the tests that need that run, and counted. The tables under the
tests test nothing.

    python load_score.py
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis")]
import load_campaign as campaign  # noqa: E402
import wp14_score as wp14  # noqa: E402
import analysis_exploratory_knobs as tables  # noqa: E402

SCORE = "SCORE.md"
Contrast = dict[str, dict[str, float]]          # setting -> arm -> weight


def read_runs(out: Path) -> pd.DataFrame:
    runs = pd.read_csv(out / campaign.RUNS, float_precision="round_trip", keep_default_na=False, na_values=[""])
    return runs.assign(error=runs.error.fillna(""))


def check_coverage(runs: pd.DataFrame, jobs: list[dict]) -> None:
    """Every run the draw asks for, each once and with the demand seed that follows from it."""
    keys = ["setting", "arm", "workload", "seed"]
    if sorted(runs[keys].itertuples(index=False, name=None)) != sorted(tuple(j[k] for k in keys) for j in jobs):
        raise SystemExit("the runs are not the ones the draw and the design ask for")


def per_workload(runs: pd.DataFrame, measure: str) -> pd.DataFrame:
    """One row per workload, one column per setting and arm."""
    value = runs.tier_none / runs.tenant_steps if measure == "refused" else runs[measure]
    return runs.assign(value=value).pivot(index="workload", columns=["setting", "arm"], values="value")


def value_of(contrast: Contrast, at: pd.DataFrame) -> pd.Series:
    return sum(weight * at[setting, arm] for setting, arms in contrast.items() for arm, weight in arms.items())


def above_zero(values: np.ndarray) -> dict:
    """The mean, its 95% interval, and the one-sided p of a mean of at most zero."""
    if len(values) < 2:
        return {"mean": math.nan, "low": math.nan, "high": math.nan, "n": len(values), "p": math.nan}
    low, high = stats.ttest_1samp(values, 0.0).confidence_interval(0.95)
    return {"mean": float(np.mean(values)), "low": float(low), "high": float(high), "n": len(values),
            "p": float(stats.ttest_1samp(values, 0.0, alternative="greater").pvalue)}


def decide(test: dict, runs: pd.DataFrame) -> dict:
    """The test with the mean of its contrast, the interval and p: of the weaker one if it has two."""
    needed = sorted({(setting, arm) for c in test["contrasts"] for setting, arms in c.items() for arm in arms})
    at = per_workload(runs, test["measure"])[needed]
    whole = at[np.isfinite(at).all(axis=1)]
    sides = [{"contrast": c, **above_zero(value_of(c, whole).to_numpy())} for c in test["contrasts"]]
    weaker = max(sides, key=lambda side: (math.isnan(side["p"]), side["p"]))
    return {**test, **weaker, "left_out": len(at) - len(whole)}


def score(runs: pd.DataFrame, design: dict) -> dict[str, dict]:
    """Every listed test, with its Holm-adjusted p and whether that supports it."""
    found = {name: decide(test, runs) for name, test in design["tests"].items()}
    adjusted = wp14.holm({name: r["p"] for name, r in found.items()}, list(found))
    return {name: {**r, "p_holm": adjusted[name], "supported": adjusted[name] < design["alpha"]}   # False for NaN
            for name, r in found.items()}


def setting_of(test: dict) -> str:
    """The setting a test is about, as the tables name it."""
    names = sorted({setting for contrast in test["contrasts"] for setting in contrast})
    return f"`{names[0]}`" if len(names) == 1 else "both"


def in_words(contrast: Contrast, measure: str) -> str:
    """{"B load": {"per_knob": 1, "joint": -1.02}} as "J(per-knob) − 1.02 J(joint)"."""
    def weighed(arms: dict[str, float]) -> str:
        terms = [("−" if weight < 0 else "+", "" if abs(weight) == 1 else f"{abs(weight):g} ", tables.LABEL[arm])
                 for arm, weight in arms.items()]
        text = " ".join(f"{sign} {times}{measure}({arm})" for sign, times, arm in terms)
        return text.removeprefix("+ ") if text.startswith("+") else text.replace("− ", "−", 1)
    if len(contrast) == 1:
        return weighed(*contrast.values())
    return "; ".join(f"`{setting}`: {weighed(arms)}" for setting, arms in contrast.items())


def test_table(results: dict[str, dict]) -> list[str]:
    L = ["| # | setting | claim | tested, per workload | workloads | left out | mean | 95% CI | p | Holm p | "
         "supported |", "|---|---|---|---|---:|---:|---:|---|---:|---:|---|"]
    L += [f"| **{name}** | {setting_of(r)} | {r['claim']} | {in_words(r['contrast'], r['measure'])} | {r['n']} | "
          f"{r['left_out']} | {r['mean']:+.4f} | [{r['low']:+.4f}, {r['high']:+.4f}] | {r['p']:.2g} | "
          f"{r['p_holm']:.2g} | {'yes' if r['supported'] else 'no'} |" for name, r in results.items()]
    return [*L, ""]


def complete(runs: pd.DataFrame) -> pd.DataFrame:
    """The runs of the workloads in which none failed."""
    return runs[~runs.workload.isin(runs.loc[runs.error != "", "workload"])]


def readings(runs: pd.DataFrame) -> list[str]:
    done = complete(runs).assign(condition=lambda rows: rows.setting)
    return ["## Readings (no test)", "",
            f"Over the {done.workload.nunique()} workloads in which no run failed. Every arm against joint control, "
            "by WP9's reading: its bootstrap intervals over the workloads.", "",
            *tables.gain_table(tables.gains(done)),
            "What the arms did with their knobs, in % of tenant-steps and of the intervals after a tenant's first:", "",
            *tables.work_table(tables.knob_use(done)),
            "The gain, apart for the workloads in which the other search refused tenants for longer than joint "
            "search did, and for the rest:", "", *tables.refusal_table(tables.by_refusals(done)),
            "The interaction index of the joint planner's decisions, in % of the objective:", "",
            *tables.index_table(tables.index_use(done))]


def report(runs: pd.DataFrame, design: dict, draw: dict) -> str:
    failed = int((runs.error != "").sum())
    return "\n".join([
        "# H9: searching the knobs apart where the replicas have work", "",
        "Written by `research/registration/load_score.py` from `load/runs.csv.gz`. The protocol is "
        "`research/registration/PROTOCOL_LOAD.md`; this file only applies it.", "",
        f"Seeds: drand round {draw['round']:,}, due {draw['round_due_utc']}, the first at least half an hour after the "
        f"protocol was public ({draw['t0']}, commit `{draw['commit'][:7]}`). {len(runs):,} runs, {failed} failed.", "",
        "## Tests", "", f"One-sided t tests over the workloads, Holm's correction over the {len(design['tests'])}, "
        f"alpha {design['alpha']:g}. The claims are the protocol's.", "", *test_table(score(runs, design)),
        *readings(runs)])


def main() -> int:
    design, draw = campaign.load_design(), campaign.small_draw.load(campaign.PROTOCOL, campaign.DRAW)
    runs = read_runs(campaign.OUT)
    workloads = campaign.draw_workloads(draw["master_seed"], int(design["workloads"]))
    check_coverage(runs, campaign.jobs(draw["master_seed"], design, workloads))
    (campaign.OUT / SCORE).write_text(report(runs, design, draw), encoding="utf-8", newline="\n")
    for name, r in score(runs, design).items():
        print(f"{name}: {'supported' if r['supported'] else 'not supported'}, {r['claim']}: mean {r['mean']:+.4f}, "
              f"Holm p {r['p_holm']:.2g}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
