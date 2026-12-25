"""Section 18 of EXPLORATORY_RERUNS.md: the dose-response pilot with light refusals.

What joint search gains over per-knob search in the pilot's 25 regimes, as
DOSE_RESPONSE_PILOT.md has it and with the runs of exploratory_dose.py. It is a
section, not a record: analysis_exploratory_reruns.py writes the file.

EXPLORATORY: no verdict.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import exploratory_dose as reruns  # noqa: E402
from analysis_fair_j import superiority  # noqa: E402

pilot = reruns.pilot
PARTNER = ["kappa", "width", "workload", "tenant_mix", "seed"]
PREDICTORS = (("index", "worst-case index"), ("quantile_index", "quantile index"),
              ("loss", "realised one-step loss"), ("costly", "share of costly disagreements"))


def load_runs() -> pd.DataFrame:
    return pd.read_csv(reruns.CSV, float_precision="round_trip")


def registered() -> pd.DataFrame:
    """The pilot's own runs."""
    return pd.read_csv(reruns.THEORY / "data" / "dose_response_runs.csv.gz", float_precision="round_trip")


def gate(runs: pd.DataFrame) -> tuple[int, int]:
    """(scores compared, scores that differ): the unchanged runs against the pilot's."""
    again = runs[runs.part == "unchanged"]
    pairs = again.merge(registered(), on=[*reruns.CELL_KEYS, "seed"], suffixes=("", "_pilot"), validate="1:1")
    if len(pairs) != len(again):
        raise ValueError("an unchanged run has no counterpart in the pilot")
    return len(pairs), int((pairs.J != pairs.J_pilot).sum())


def regimes(runs: pd.DataFrame) -> pd.DataFrame:
    """One row per regime: the mean gain of joint search, its 95% CI over the
    design points, and the means of what the joint planner logged."""
    joint, apart = (runs[runs.search == s].set_index(PARTNER) for s in ("joint", "decoupled"))
    if not joint.index.sort_values().equals(apart.index.sort_values()):
        raise ValueError("a run has no partner in the other search")
    pairs = joint.assign(gain=apart.J - joint.J)
    rows = []
    for (kappa, width), at in pairs.groupby(level=["kappa", "width"]):
        low, high = superiority(at.gain.to_numpy())["ci"]
        rows.append({"kappa": kappa, "width": width, "gain": at.gain.mean(), "low": low, "high": high,
                     **{column: at[column].mean() for column, _ in PREDICTORS}})
    return pd.DataFrame(rows)


def _gain_table(before: pd.DataFrame, after: pd.DataFrame) -> list[str]:
    old, new = (frame.set_index(["kappa", "width"]) for frame in (before, after))
    L = ["| kappa \\ width | " + " | ".join(str(w) for w in pilot.WIDTHS) + " |",
         "|---|" + "---:|" * len(pilot.WIDTHS)]
    for kappa in pilot.KAPPAS:
        cells = (f"{old.gain[(kappa, w)]:+.4f} → {new.gain[(kappa, w)]:+.4f} "
                 f"[{new.low[(kappa, w)]:+.4f}, {new.high[(kappa, w)]:+.4f}]" for w in pilot.WIDTHS)
        L.append(f"| {kappa:g} | " + " | ".join(cells) + " |")
    return [*L, ""]


def section(runs: pd.DataFrame) -> list[str]:
    light = runs[runs.part == "refused"]
    before, after = regimes(registered()), regimes(light)
    compared, differ = gate(runs)
    return ["## 18. The dose-response pilot, with refused requests that hardly load the replicas", "",
            "Section 14's change in programme 2's pilot (`research/theory/DOSE_RESPONSE_PILOT.md`): the same 25 "
            f"regimes, arms and seeds (`exploratory_dose.py`, {len(light):,} runs). kappa is the share of an AI "
            "request's work that lands on the replicas, width the replicas a tenant may move per interval.", "",
            f"**Validity gate: {'HOLDS' if not differ else 'FAILS'}.** Unchanged runs against the pilot's: "
            f"{compared:,} scores compared, {differ} differ.", "",
            "What joint search gains, J(decoupled) minus J(joint): in the pilot → with light refusals, and the 95% CI "
            "of the second:", "", *_gain_table(before, after),
            f"Rank correlation of the 25 gains, pilot against light refusals: "
            f"{pilot.spearman(before.gain, after.gain):+.2f}. Theorem 1 applies to "
            f"{int(light.theorem_applies.sum()):,} of {int(light.decisions.sum()):,} logged decisions, "
            f"{int(light.theorem_violations.sum())} violations.", "",
            "| what is logged per decision | rank correlation with the gain, pilot | light refusals |",
            "|---|---:|---:|",
            *[f"| {label} | {pilot.spearman(before[column], before.gain):+.2f} | "
              f"{pilot.spearman(after[column], after.gain):+.2f} |" for column, label in PREDICTORS], ""]
