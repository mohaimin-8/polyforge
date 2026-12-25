"""PREREG_REFUSAL.md -> RESULTS_REFUSAL.md.

Where a refused request hardly loads the replicas, do separate loops lose to joint search, and
does deciding the replicas before the refusal give most of it back? Five contrasts on four sets
of runs whose seeds come from a public random round. FROZEN with the pre-registration. The
objective and the superiority rule are LEVEL's (J_L, FAIR_J rule), imported unchanged.

    python analysis_refusal.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import refusal_campaign as campaign  # noqa: E402
from analysis_fair_j import ALPHA, BOOT_N, BOOT_SEED, DESIGN, superiority  # noqa: E402
from analysis_level import ci, prepare  # noqa: E402
from refusal_campaign import (  # noqa: E402
    JOINT, KEEPER_JOINT, KEEPER_SEPARATE, REPLICAS_FIRST, SEPARATE, TIER_FIRST)
from stats import holm_bonferroni, record_path  # noqa: E402

RECORD = "RESULTS_REFUSAL.md"
REPS = 5
SETS = {"M": "main matrix", "R": "monotone agent row", "L": "replicas one interval late", "O": "held-out workload"}
EXPECTED = {"M": 1440, "R": 1440, "L": 1440, "O": 480}
Cell = tuple[str, str]                                      # plant, arm
GAIN: dict[Cell, float] = {("light", JOINT): 1.0, ("light", SEPARATE): -1.0}
CONTRASTS: dict[int, tuple[str, dict[Cell, float]]] = {
    1: ("joint search beats separate search where refusals are light", GAIN),
    2: ("... by more than where a refused request leaves all of its work",
        {**GAIN, ("full", JOINT): -1.0, ("full", SEPARATE): 1.0}),
    3: ("... by more than for the controller that keeps its replicas",
        {**GAIN, ("light", KEEPER_JOINT): -1.0, ("light", KEEPER_SEPARATE): 1.0}),
    4: ("one round, replicas first, gives back more than half of it",
        {("light", REPLICAS_FIRST): 1.0, ("light", JOINT): -0.5, ("light", SEPARATE): -0.5}),
    5: ("one round is better with the replicas first than with the tier first",
        {("light", REPLICAS_FIRST): 1.0, ("light", TIER_FIRST): -1.0})}
TESTS = {f"RO-{key}{number}": (key, number) for key in SETS for number in CONTRASTS}
CELLS = [(plant, arm) for plant, arms in campaign.ARMS.items() for arm in arms]


def by_point(df: pd.DataFrame) -> pd.DataFrame:
    """Mean J_L per design point (rows) and cell (columns): only points where every cell has its reps."""
    scored = prepare(df).groupby([*DESIGN, "plant", "system"]).J_L.agg(["mean", "size"]).unstack(["plant", "system"])
    complete = scored["size"].reindex(columns=CELLS).eq(REPS).all(axis=1)
    return scored["mean"].loc[complete, CELLS].sort_index()


def seeds_line(frames: dict[str, pd.DataFrame], draw: dict) -> str:
    """Which round the demand came from, and whether every run's seed follows from it."""
    wrong = 0
    for key, df in frames.items():
        due = {(j.run.workload, j.run.tenant_mix, j.run.cluster_size, j.run.rep): j.run.seed
               for j in campaign.jobs(campaign.EXPERIMENTS[key], draw["master_seed"])}
        runs = df[[*DESIGN, "rep", "seed"]].itertuples(index=False)
        wrong += sum(due.get(tuple(point)) != seed for *point, seed in runs)
    return (f"Seeds: drand round {draw['round']:,}, due {draw['round_due_utc']}, half an hour after the protocol was "
            f"public ({draw['t0']}, commit {draw['commit'][:7]}). Runs whose seed does not follow from it: {wrong}.")


def contrast(points: pd.DataFrame, weights: dict[Cell, float]) -> np.ndarray:
    return sum(points[cell] * weight for cell, weight in weights.items()).to_numpy()


def verdicts(points: dict[str, pd.DataFrame]) -> dict[str, dict]:
    """Every test by LEVEL's rule: Holm over the family, and the interval of the mean below 0."""
    raw = {t: superiority(contrast(points[key], CONTRASTS[number][1]))
           for t, (key, number) in TESTS.items() if key in points}
    holm = holm_bonferroni({t: r["p"] for t, r in raw.items()}, ALPHA) if raw else {}
    return {t: {**r, "threshold": holm[t]["threshold"], "pass": bool(holm[t]["reject"] and r["ci"][1] < 0)}
            for t, r in raw.items()}


def _arm_table(df: pd.DataFrame, points: pd.DataFrame) -> list[str]:
    L = ["| plant | arm | J_L | cost $ | violation | Jain | requests refused | tenant-steps refused | "
         "steps per refusal |", "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for plant, arm in CELLS:
        s = df[(df.plant == plant) & (df.system == arm)]
        L.append(f"| {plant} | `{arm}` | {points[plant, arm].mean():.4f} | {s.total_cost_usd.mean():.3f} | "
                 f"{s.mean_violation.mean():.4f} | {s.mean_jain.mean():.4f} | {s.shed_request_share.mean():.1%} | "
                 f"{s.refused_steps.sum() / s.tenant_steps.sum():.1%} | "
                 f"{s.refused_steps.sum() / max(1, s.refusals.sum()):.1f} |")
    return [*L, ""]


def _test_table(points: dict[str, pd.DataFrame]) -> list[str]:
    L = [f"## Confirmatory: one Holm family of {len(TESTS)}", "",
         "| id | runs | claim | design points | mean ΔJ_L | d_z | 95% CI | points below 0 | Wilcoxon p | "
         "Holm threshold | verdict |", "|---|---|---|---:|---:|---:|---|---:|---:|---:|---|"]
    for t, r in verdicts(points).items():
        key, number = TESTS[t]
        L.append(f"| **{t}** | {SETS[key]} | {CONTRASTS[number][0]} | {r['n']} | {r['mean']:+.4f} | {r['dz']:+.2f} | "
                 f"{ci(*r['ci'])} | {r['better']:.0%} | {r['p']:.3g} | {r['threshold']:.4f} | "
                 f"{'PASS' if r['pass'] else 'FAIL'} |")
    return [*L, ""]


def _worth(points: pd.DataFrame, plant: str, joint: str, separate: str) -> str:
    mean = points[[(plant, joint), (plant, separate)]].mean()
    return f"{mean[plant, joint] / mean[plant, separate] - 1:+.1%}"


def _readings(frames: dict[str, pd.DataFrame], points: dict[str, pd.DataFrame]) -> list[str]:
    L = ["## Readings (no test)", "",
         "What joint search is worth, in percent of separate search's J_L, and the share of LEVEL's gain that one "
         "round gives back:", "",
         "| runs | LEVEL's controller, light | full | LEVEL2's, light | replicas first gives back | tier first |",
         "|---|---:|---:|---:|---:|---:|"]
    for key, p in points.items():
        separate, joint, first, tier = (p["light", a].mean() for a in (SEPARATE, JOINT, REPLICAS_FIRST, TIER_FIRST))
        L.append(f"| {SETS[key]} | {_worth(p, 'light', JOINT, SEPARATE)} | {_worth(p, 'full', JOINT, SEPARATE)} | "
                 f"{_worth(p, 'light', KEEPER_JOINT, KEEPER_SEPARATE)} | "
                 f"{(separate - first) / (separate - joint):.0%} | {(separate - tier) / (separate - joint):.0%} |")
    L += ["", "Every tenant-step that LEVEL's separate search refuses with light refusals:", "",
          "| runs | refused | joint search would serve | begins: the replica loop would add | "
          "the tier loop alone would serve: the replica loop would drop | neither loop alone would serve |",
          "|---|---:|---:|---:|---:|---:|"]
    for key, df in frames.items():
        n = df[(df.plant == "light") & (df.system == SEPARATE)].sum(numeric_only=True)
        L.append(f"| {SETS[key]} | {int(n.refused_steps):,} | {1 - n.joint_refuses_too / n.refused_steps:.1%} | "
                 f"{n.begun_adding_replicas / max(1, n.begun):.1%} of {int(n.begun):,} | "
                 f"{n.clash_dropping_replicas / max(1, n.clash):.1%} of {int(n.clash):,} | "
                 f"{n.no_knob_alone / n.refused_steps:.1%} |")
    return [*L, ""]


def build(frames: dict[str, pd.DataFrame], draw: dict) -> str:
    points = {key: by_point(df) for key, df in frames.items()}
    L = ["# REFUSAL: separate loops where refusals leave the replicas idle", "",
         "Generated by `analysis_refusal.py`, frozen with `PREREG_REFUSAL.md`. A refused request leaves a twentieth of "
         "its work on the replicas (`light`) or all of it (`full`, the registered plant). Objective J_L and the FAIR_J "
         "rule as in LEVEL: PASS = one-sided Wilcoxon at its Holm threshold AND the 95% bootstrap CI of the mean over "
         f"design points below 0 ({BOOT_N:,} resamples, seed {BOOT_SEED}). Negative = the claim's direction.", "",
         seeds_line(frames, draw), ""]
    for key, df in frames.items():
        L += [f"## {key}: {SETS[key]} (`{campaign.EXPERIMENTS[key]}`)", "",
              f"Validity: {len(df):,} runs of {EXPECTED[key]:,} expected; {len(points[key])} of "
              f"{df[DESIGN].drop_duplicates().shape[0]} design points complete.", "", *_arm_table(df, points[key])]
    return "\n".join([*L, *_test_table(points), *_readings(frames, points)])


def main() -> int:
    files = {key: campaign.csv_of(experiment) for key, experiment in campaign.EXPERIMENTS.items()}
    frames = {key: pd.read_csv(f, float_precision="round_trip") for key, f in files.items() if f.exists()}
    draw = campaign.small_draw.load(campaign.PROTOCOL, campaign.DRAW) if frames else {}
    text = build(frames, draw) if frames else "# REFUSAL\n\nNo campaign has run.\n"
    out = record_path(RECORD)
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
