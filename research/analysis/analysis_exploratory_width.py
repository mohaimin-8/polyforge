"""Section 17 of EXPLORATORY_RERUNS.md: the width experiment with light refusals.

WIDTH scored once more by its own frozen functions (analysis_width.py): as
registered, and with the runs of exploratory_width.py for the two plants whose
replicas carry AI work. It is a section, not a record:
analysis_exploratory_reruns.py writes the file.

EXPLORATORY: "holds" means WIDTH's own rule applied to these numbers. It is not
a verdict.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analysis_width as width  # noqa: E402
import exploratory_width as reruns  # noqa: E402

RESULTS = HERE.parents[1] / "eval" / "results"
KEYS = ["system", *reruns.CELL_KEYS]
QUANTITIES = (("gain, rate-limited steps", "g_narrow"), ("gain, wide steps", "g_wide"),
              ("what wide steps add to the gain", "did"),
              ("the joint arm's own J, rate-limited minus wide steps", "rate_limit"))
Frames = dict[str, pd.DataFrame]


def load_runs() -> pd.DataFrame:
    return pd.read_csv(reruns.CSV, float_precision="round_trip")


def registered() -> Frames:
    return {plant: pd.read_csv(RESULTS / f"metrics_matrix_width_{plant}.csv.gz", float_precision="round_trip")
            for plant in width.PLANTS}


def changed(runs: pd.DataFrame) -> Frames:
    """The registered frames with the two re-run plants replaced."""
    light = runs[runs.part == "refused"]
    return {**registered(), **{plant: light[light.plant == plant] for plant in reruns.PLANTS}}


def gate(runs: pd.DataFrame) -> tuple[int, int]:
    """(values compared, values that differ): the unchanged runs against their exports."""
    compared = differ = 0
    before = registered()
    for plant, again in runs[runs.part == "unchanged"].groupby("plant"):
        pairs = again.merge(before[plant], on=KEYS, suffixes=("", "_registered"), validate="1:1")
        if len(pairs) != len(again):
            raise ValueError(f"{plant}: an unchanged run has no registered counterpart")
        for metric in reruns.METRICS:
            ours, theirs = pairs[metric], pairs[f"{metric}_registered"]
            both_empty = ours.isna() & theirs.isna()          # the counter only the tracked arms keep
            compared += int((~both_empty).sum())
            differ += int(((ours != theirs) & ~both_empty).sum())
    return compared, differ


def readings(frames: Frames) -> dict[str, bool]:
    """WIDTH's five predictions by its own rules, prediction -> holds."""
    res = width.score({plant: width.prepare(frame) for plant, frame in frames.items()})
    return {**{h: r["pass"] for h, r in res["mech"].items()}, "WD-H3": res["WD-H3"],
            **{f"WD-H4[{plant}]": held for plant, held in res["WD-H4"].items()},
            **{h: r["pass"] for h, r in res["rate"].items()}}


def _effect(values: pd.Series) -> str:
    low, high = width.ci(values.to_numpy())
    return f"{values.mean():+.4f} | [{low:+.4f}, {high:+.4f}]"


def _disagreement(frame: pd.DataFrame, arm: str) -> str:
    return f"{frame[frame.system == arm].coordination_disagreement_share.mean():.2%}"


def section(runs: pd.DataFrame) -> list[str]:
    before, light = registered(), changed(runs)
    compared, differ = gate(runs)
    held, held_light = readings(before), readings(light)
    L = ["## 17. The width experiment, with refused requests that hardly load the replicas", "",
         "Section 14's change in WIDTH, on the two plants whose replicas carry AI work "
         f"(`exploratory_width.py`, {int((runs.part == 'refused').sum()):,} runs on the registered seeds). On the "
         "live-fitted plant no AI request loads a replica, so its registered runs stand. A gain is J of the "
         "decoupled arm minus J of the joint arm.", "",
         f"**Validity gate: {'HOLDS' if not differ else 'FAILS'}.** Unchanged runs against their registered exports: "
         f"{compared:,} metric values compared, {differ} differ.", "",
         "| plant | quantity | registered | 95% CI | light refusals | 95% CI |", "|---|---|---:|---|---:|---|"]
    for plant in reruns.PLANTS:
        a, b = (width.gains(width.prepare(frames[plant])) for frames in (before, light))
        L += [f"| {plant} | {name} | {_effect(a[column])} | {_effect(b[column])} |" for name, column in QUANTITIES]
    L += ["", "How often the two searches disagree about a tenant's best response:", "",
          "| plant | rate-limited, registered | light refusals | wide, registered | light refusals |",
          "|---|---:|---:|---:|---:|"]
    for plant in reruns.PLANTS:
        L.append(f"| {plant} | " + " | ".join(_disagreement(frames[plant], arm)
                                              for arm in (width.NARROW_JOINT, width.WIDE_JOINT)
                                              for frames in (before, light)) + " |")
    L += ["", "WIDTH's predictions by its own rules, applied to these numbers (not verdicts):", "",
          "| prediction | registered | light refusals |", "|---|---|---|",
          *[f"| {h} | {'holds' if held[h] else 'no'} | {'holds' if held_light[h] else 'no'} |" for h in held], ""]
    return L
