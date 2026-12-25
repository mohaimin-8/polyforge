"""Section 15 of EXPLORATORY_RERUNS.md: the level field with light refusals.

The three campaigns that set the arms on a level field, scored once more by
their own frozen functions: as registered, and with the runs of
exploratory_level.py in place of every arm that may refuse a request. It is a
section, not a record: analysis_exploratory_reruns.py writes the file.

EXPLORATORY: "rule holds" means the campaign's own two-part rule applied to
these numbers. It is not a verdict.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analysis_level as level  # noqa: E402
import analysis_level2 as level2  # noqa: E402
import analysis_level_lag as level_lag  # noqa: E402
import exploratory_level as reruns  # noqa: E402
from analysis_fair_j import ALPHA, design_diffs, superiority  # noqa: E402
from stats import holm_bonferroni  # noqa: E402

RESULTS = HERE.parents[1] / "eval" / "results"
Frames = Callable[[str], pd.DataFrame]
# campaign -> its treatment and its tests, id -> (experiment, comparator)
CAMPAIGNS = {
    "LEVEL": (level.TREATMENT, {t: (level.CAMPAIGNS[key][0], arm) for t, (key, arm) in level.TESTS.items()}),
    "LEVEL_LAG": (level_lag.TREATMENT,
                  {t: (level_lag.CAMPAIGNS[key][0], arm) for t, (key, arm) in level_lag.TESTS.items()}),
    "LEVEL2": (level2.TREATMENT, {t: (level2.CAMPAIGNS[key][0], arm) for t, (key, arm) in level2.TESTS.items()}),
}
RUNS = {"matrix_level": "main matrix", "matrix_level_mono": "monotone agent row",
        "matrix_level_lag": "replicas late", "matrix_level_heldout": "held-out", "matrix_level_trace": "BurstGPT",
        "matrix_level_lag2": "replicas late", "matrix_level_inst2": "main matrix",
        "matrix_level2": "main matrix", "matrix_level2_mono": "monotone agent row",
        "matrix_level2_lag": "replicas late", "matrix_level2_heldout": "held-out",
        "matrix_level2_trace": "BurstGPT", "matrix_level2_gpu": "GPU prices"}
UNGATED = ("layered_small_level_capped", "layered_costaware_gpu_capped")
SEARCH_HEADING = "### What joint search is worth with light refusals"
# The controller of the main comparison, as LEVEL ran it, and LEVEL's arms that never refuse.
# LEVEL's traces did not run it.
PUBLISHED = "jcac_converged"
PUBLISHED_RUNS = ("matrix_level", "matrix_level_mono", "matrix_level_lag", "matrix_level_heldout")
NEVER_REFUSE = ("hpa_level_capped", "keda_level_capped", "layered_small_level_capped", "static_share")


@dataclass(frozen=True)
class Scored:
    id: str
    experiment: str
    comparator: str
    mean: float
    ci: tuple[float, float]
    passes: bool


def load_runs() -> pd.DataFrame:
    return pd.read_csv(reruns.CSV, float_precision="round_trip")


def registered(experiment: str) -> pd.DataFrame:
    frame = pd.read_csv(RESULTS / f"metrics_{experiment}.csv.gz", float_precision="round_trip")
    return frame.reindex(columns=[*level.KEYS, "seed", *level.COLUMNS])


def changed(runs: pd.DataFrame) -> Frames:
    """The registered frames with every refusing arm's runs replaced."""
    def frame(experiment: str) -> pd.DataFrame:
        before = registered(experiment)
        light = runs[(runs.experiment == experiment) & (runs.part == "refused")]
        missing = set(before[before.tier_none_step_share > 0].system) - set(light.system)
        if missing:
            raise ValueError(f"{experiment}: {sorted(missing)} may refuse requests but did not run again")
        kept = before[~before.system.isin(light.system)]
        return pd.concat([kept, light.reindex(columns=before.columns)], ignore_index=True)
    return frame


def prepared(frames: Frames, experiment: str) -> pd.DataFrame:
    frame = frames(experiment)
    whole = level.complete(frame, sorted(set(frame.system)), frame.rep.nunique())
    if len(whole) != len(frame):
        raise ValueError(f"{experiment}: a design point misses runs")
    return level.prepare(frame)


def tests(frames: Frames, campaign: str) -> list[Scored]:
    """The campaign's tests on J_L by its own rule: Holm over its family, and the interval."""
    treatment, family = CAMPAIGNS[campaign]
    ready = {experiment: prepared(frames, experiment) for experiment in {e for e, _ in family.values()}}
    raw = {t: superiority(design_diffs(ready[e], treatment, arm, "J_L")) for t, (e, arm) in family.items()}
    holm = holm_bonferroni({t: r["p"] for t, r in raw.items()}, ALPHA)
    return [Scored(t, *family[t], r["mean"], r["ci"], bool(holm[t]["reject"] and r["ci"][1] < 0))
            for t, r in raw.items()]


def ungated_tests(scored: dict[str, tuple[list[Scored], list[Scored]]]) -> dict[str, tuple[int, int, int]]:
    """Per stack without a budget gate: (tests, rule holds as registered, rule holds with light refusals)."""
    pairs = [(a, b) for before, after in scored.values() for a, b in zip(before, after, strict=True)]
    return {arm: (sum(a.comparator == arm for a, _ in pairs),
                  sum(a.passes for a, _ in pairs if a.comparator == arm),
                  sum(b.passes for a, b in pairs if a.comparator == arm)) for arm in UNGATED}


def coordination(frames: Frames, experiment: str, treatment: str) -> tuple[float, tuple[float, float], float]:
    """Joint minus decoupled search on J_L: mean, 95% CI, share of the decoupled arm's J_L."""
    frame = prepared(frames, experiment)
    mean, low, high = level.effect(frame, treatment, f"{treatment}_decoupled", "J_L")
    return mean, (low, high), mean / frame[frame.system == f"{treatment}_decoupled"].J_L.mean()


def published_controller(frames: Frames, experiment: str) -> dict[tuple[str, str], tuple[float, float, float, float]]:
    """(arm, score) -> the published controller minus the arm: mean, 95% CI, share of the arm's score."""
    frame = prepared(frames, experiment)
    base = frame.groupby("system")[["J", "J_L"]].mean()
    effects = {(arm, score): level.effect(frame, PUBLISHED, arm, score)
               for arm in NEVER_REFUSE for score in ("J", "J_L")}
    return {key: (*effect, effect[0] / base.loc[key]) for key, effect in effects.items()}


def gate(runs: pd.DataFrame) -> tuple[int, int]:
    """(values compared, values that differ): the unchanged runs against their exports."""
    compared = differ = 0
    for experiment, again in runs[runs.part == "published"].groupby("experiment"):
        pairs = again.merge(registered(experiment), on=level.KEYS, suffixes=("", "_registered"), validate="1:1")
        if len(pairs) != len(again):
            raise ValueError(f"{experiment}: an unchanged run has no registered counterpart")
        compared += len(pairs) * len(reruns.METRICS)
        differ += sum(int((pairs[m] != pairs[f"{m}_registered"]).sum()) for m in reruns.METRICS)
    return compared, differ


def _effect(mean: float, ci: tuple[float, float]) -> str:
    return f"{mean:+.4f} | [{ci[0]:+.4f}, {ci[1]:+.4f}]"


def _holds(test: Scored) -> str:
    return "holds" if test.passes else "no"


def _campaign_table(campaign: str, before: list[Scored], after: list[Scored]) -> list[str]:
    return [f"**{campaign}**, treatment `{CAMPAIGNS[campaign][0]}`. The rule holds for "
            f"{sum(t.passes for t in before)} of {len(before)} tests as registered and for "
            f"{sum(t.passes for t in after)} with light refusals.", "",
            "| test | runs | comparator | ΔJ_L, registered | 95% CI | rule | ΔJ_L, light refusals | 95% CI | rule |",
            "|---|---|---|---:|---|---|---:|---|---|",
            *[f"| {a.id} | {RUNS[a.experiment]} | `{a.comparator}` | {_effect(a.mean, a.ci)} | {_holds(a)} | "
              f"{_effect(b.mean, b.ci)} | {_holds(b)} |" for a, b in zip(before, after, strict=True)], ""]


def _coordination_table(light: Frames) -> list[str]:
    rows = [(campaign, experiment, CAMPAIGNS[campaign][0]) for campaign in ("LEVEL", "LEVEL2")
            for experiment in dict.fromkeys(e for e, _ in CAMPAIGNS[campaign][1].values())]
    L = [SEARCH_HEADING, "", "The joint search minus the decoupled one, by the planner each campaign tested:", "",
         "| campaign | runs | ΔJ_L, registered | 95% CI, registered | %, registered | ΔJ_L, light refusals | "
         "95% CI, light refusals | %, light refusals |",
         "|---|---|---:|---|---:|---:|---|---:|"]
    for campaign, experiment, treatment in rows:
        a, b = (coordination(frames, experiment, treatment) for frames in (registered, light))
        L.append(f"| {campaign} | {RUNS[experiment]} | {_effect(*a[:2])} | {a[2]:+.1%} | "
                 f"{_effect(*b[:2])} | {b[2]:+.1%} |")
    return [*L, ""]


def _published_table(light: Frames) -> list[str]:
    L = [f"The published controller (`{PUBLISHED}`) in LEVEL's runs, minus each arm that never refuses, under the "
         "four counts of section 14: J sends no bill for a refused request, J_L does. LEVEL's traces did not run it.",
         "", "| runs | minus | J, full work | J_L, full work | J, a twentieth of the work | J_L, a twentieth |",
         "|---|---|---:|---:|---:|---:|"]
    for experiment in PUBLISHED_RUNS:
        full, little = (published_controller(frames, experiment) for frames in (registered, light))
        for arm in NEVER_REFUSE:
            counts = (full[(arm, "J")], full[(arm, "J_L")], little[(arm, "J")], little[(arm, "J_L")])
            L.append(f"| {RUNS[experiment]} | `{arm}` | " + " | ".join(
                f"{mean:+.4f} ({share:+.1%}) [{low:+.4f}, {high:+.4f}]" for mean, low, high, share in counts) + " |")
    return [*L, ""]


def _outcome_table(light: Frames, experiment: str) -> list[str]:
    L = [f"The arms that may refuse, in LEVEL2's {RUNS[experiment]} runs:", "",
         "| arm | plant | J_L | cost ($) | mean violation | requests refused |", "|---|---|---:|---:|---:|---:|"]
    for arm in (a for a in reruns.REFUSING if a in set(registered(experiment).system)):
        for plant, frames in (("registered", registered), ("light refusals", light)):
            s = prepared(frames, experiment).query("system == @arm")
            L.append(f"| `{arm}` | {plant} | {s.J_L.mean():.4f} | {s.total_cost_usd.mean():.3f} | "
                     f"{s.mean_violation.mean():.4f} | {s.shed_request_share.mean():.1%} |")
    return [*L, ""]


def section(runs: pd.DataFrame) -> list[str]:
    light, (compared, differ) = changed(runs), gate(runs)
    scored = {campaign: (tests(registered, campaign), tests(light, campaign)) for campaign in CAMPAIGNS}
    ungated = ungated_tests(scored)
    L = ["## 15. The level field, with refused requests that hardly load the replicas", "",
         "Section 14's change in LEVEL, LEVEL_LAG and LEVEL2. Every arm that may refuse a request ran again on its "
         "registered cells and seeds (`exploratory_level.py`, "
         f"{int((runs.part == 'refused').sum()):,} runs); an arm that never refuses keeps its registered runs. No arm "
         "is tuned again. ΔJ_L is each campaign's registered objective, which bills a refused request at the small "
         "tier's price; *rule* is the campaign's own two-part rule applied to the numbers beside it, not a verdict.",
         "",
         f"**Validity gate: {'HOLDS' if not differ else 'FAILS'}.** Unchanged runs against their registered exports: "
         f"{compared:,} metric values compared, {differ} differ.", ""]
    for campaign, (before, after) in scored.items():
        L += _campaign_table(campaign, before, after)
    L += ["The tests against a per-layer stack without a budget gate:", "",
          "| stack | tests | rule holds, registered | rule holds, light refusals |", "|---|---:|---:|---:|",
          *[f"| `{arm}` | {n} | {before} | {after} |" for arm, (n, before, after) in ungated.items()], ""]
    return [*L, *_coordination_table(light), *_published_table(light), *_outcome_table(light, "matrix_level2"),
            *_outcome_table(light, "matrix_level2_trace"),
            "On the BurstGPT windows the planners' runs come back unchanged. All traffic there is AI, and a refused "
            "request is 30 s late whatever load it leaves, so the load tells a planner nothing. The gated stack's "
            "replica rule does read the load.", ""]
