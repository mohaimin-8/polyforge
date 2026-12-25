"""Section 19 of EXPLORATORY_RERUNS.md: why separate search refuses more.

What each planner's refusals look like, what other searches would do in their
place, what other ways of deciding the knobs are worth, what the campaigns'
separate searches owe to staying put, how light a refusal must be for joint search
to gain, and how little a controller must care to keep its replicas. Built from the
runs of exploratory_refusals.py. It is a section, not a record:
analysis_exploratory_reruns.py writes the file.

EXPLORATORY: no verdict.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analysis_exploratory_level as level_field  # noqa: E402
import analysis_level as level  # noqa: E402
import exploratory_refusals as reruns  # noqa: E402
from stats import composite_objective  # noqa: E402

MAIN = "matrix_jointness"
KEYS = ["experiment", "system", *reruns.CELL_KEYS, "seed"]
CAMPAIGN = {experiment: {reruns.PUBLISHED: "JOINTNESS", reruns.CORRECTED: "LEVEL", reruns.RATCHET: "LEVEL2"}[pair]
            for experiment, pair in reruns.ARMS.items()}
RUNS = {**level_field.RUNS, MAIN: "main matrix"}
JOINT_ARM, SEPARATE_ARM = reruns.CORRECTED
JOINT, SEPARATE = "joint", "separate"
SEARCH = {arm: name for pair in reruns.PLANNERS for arm, name in zip(pair, (JOINT, SEPARATE), strict=True)}
WAYS = {reruns.NO_VETO: "all knobs at once, always carried out",
        SEPARATE_ARM: "all knobs at once, unless staying scores better (separate search)",
        reruns.TIER_FIRST: "once round, tier first",
        reruns.REPLICAS_FIRST: "once round, replicas first",
        reruns.KNOBWISE: "round and round until no knob moves",
        JOINT_ARM: "every combination (joint search)"}
PLANT = {"full": "registered", "light": "light refusals"}
CAUSES = {"joint_refuses_too": "refuses too", "begun": "serves; the refusal begins here",
          "clash": "serves; so would the tier alone", "no_knob_alone": "serves; no knob alone would"}
COUNTS = ["tenant_steps", "refused_steps", "refusals", "replicas_refusing", "replicas_serving", *CAUSES,
          "begun_adding_replicas", "clash_dropping_replicas", "joint_adds_replicas"]
Effect = tuple[float, float, float]


def load_runs() -> pd.DataFrame:
    return pd.read_csv(reruns.CSV, float_precision="round_trip")


def made_before(level_runs: pd.DataFrame, main: pd.DataFrame, main_light: pd.DataFrame) -> pd.DataFrame:
    """The same runs as they were first made: the campaigns' exports, and sections 14 and 15 for light
    refusals. JOINTNESS's runs do not count refused requests, so its rows lack what follows from them."""
    frames = [level_field.registered(e).assign(experiment=e, plant="full") for e in reruns.ARMS if e != MAIN]
    frames += [main.assign(experiment=MAIN, plant="full"), main_light.assign(experiment=MAIN, plant="light"),
               level_runs[level_runs.part == "refused"].assign(plant="light")]
    return pd.concat(frames, ignore_index=True)[[*KEYS, "plant", *reruns.METRICS]]


def gate(runs: pd.DataFrame, before: pd.DataFrame) -> tuple[int, int]:
    """(values compared, values that differ): looking at a refusal must change no run."""
    again = runs[runs.system.isin(SEARCH) & runs.plant.isin(reruns.PLANTS)]
    pairs = again.merge(before, on=[*KEYS, "plant"], suffixes=("", "_before"), validate="1:1")
    if len(pairs) != len(again):
        raise ValueError(f"{len(again) - len(pairs)} runs have no earlier counterpart")
    compared = differ = 0
    for experiment, rows in pairs.groupby("experiment"):
        for metric in reruns.METRICS:
            earlier = rows[f"{metric}_before"]
            if earlier.notna().all():
                compared += len(rows)
                differ += int((rows[metric] != earlier).sum())
            elif experiment != MAIN or earlier.notna().any():
                raise ValueError(f"{experiment}: no earlier {metric} for {int(earlier.isna().sum())} runs")
    return compared, differ


def totals(runs: pd.DataFrame) -> pd.DataFrame:
    """The counts per set of runs, plant and arm."""
    counts = runs.groupby(["experiment", "plant", "system"])[COUNTS].sum()
    if not counts[list(CAUSES)].sum(axis=1).equals(counts.refused_steps):
        raise ValueError("the causes do not cover the refused steps")
    return counts


def scored(runs: pd.DataFrame, experiment: str, plant: str) -> pd.DataFrame:
    """The runs with `score`, their campaign's own objective: J, which sends no bill for a refused
    request, for JOINTNESS, and J_L, which does, for the others."""
    frame = runs[(runs.experiment == experiment) & (runs.plant == plant)]
    if experiment == MAIN:
        return frame.assign(score=composite_objective(frame))
    return level.prepare(frame).rename(columns={"J_L": "score"})


def versus(runs: pd.DataFrame, experiment: str, plant: str, a: str, b: str) -> tuple[Effect, float]:
    """Arm a minus arm b in their campaign's objective with its 95% CI, and its share of arm b's."""
    frame = scored(runs, experiment, plant)
    effect = level.effect(frame, a, b, "score")
    return effect, effect[0] / frame[frame.system == b].score.mean()


def _share(counts: pd.DataFrame, experiment: str, plant: str, arm: str) -> float:
    n = counts.loc[(experiment, plant, arm)]
    return n.refused_steps / n.tenant_steps


def _refusal_table(counts: pd.DataFrame) -> list[str]:
    L = ["| campaign | runs | search | plant | tenant-steps refused | steps per refusal | replicas, refusing | "
         "replicas, serving |", "|---|---|---|---|---:|---:|---:|---:|"]
    for (experiment, plant, arm), n in counts.iterrows():
        if arm in SEARCH and plant in PLANT:
            L.append(f"| {CAMPAIGN[experiment]} | {RUNS[experiment]} | {SEARCH[arm]} | {PLANT[plant]} | "
                     f"{n.refused_steps / n.tenant_steps:.1%} | {n.refused_steps / n.refusals:.1f} | "
                     f"{n.replicas_refusing / n.refused_steps:.1f} | "
                     f"{n.replicas_serving / (n.tenant_steps - n.refused_steps):.1f} |")
    return [*L, ""]


def _cause_table(counts: pd.DataFrame) -> list[str]:
    L = ["| campaign | runs | plant | refused tenant-steps | " + " | ".join(CAUSES.values()) + " |",
         "|---|---|---|---:|" + "---:|" * len(CAUSES)]
    for (experiment, plant, arm), n in counts.iterrows():
        if SEARCH.get(arm) == SEPARATE and plant in PLANT:
            shares = " | ".join(f"{n[cause] / n.refused_steps:.1%}" for cause in CAUSES)
            L.append(f"| {CAMPAIGN[experiment]} | {RUNS[experiment]} | {PLANT[plant]} | "
                     f"{int(n.refused_steps):,} | {shares} |")
    return [*L, ""]


def _cells(versus_other: tuple[Effect, float] | None) -> str:
    """A difference with its interval, and its share, as two table cells."""
    if versus_other is None:
        return "— | —"
    (mean, low, high), share = versus_other
    return f"{mean:+.4f} [{low:+.4f}, {high:+.4f}] | {share:+.1%}"


def ways_table(runs: pd.DataFrame, counts: pd.DataFrame) -> list[str]:
    """LEVEL's controller deciding its knobs in six ways."""
    L = ["| runs | plant | how the knobs are decided | tenant-steps refused | steps per refusal | J_L | "
         "recovers of joint search's gain | minus separate search | % of separate search | joint search minus this | "
         "% of this |", "|---|---|---|---:|---:|---:|---:|---|---:|---|---:|"]
    for experiment in reruns.OTHER_WAYS_ON:
        for plant in reruns.PLANTS:
            frame = scored(runs, experiment, plant)
            mean = frame.groupby("system").score.mean()
            for arm, name in WAYS.items():
                gained = None if arm == SEPARATE_ARM else versus(runs, experiment, plant, arm, SEPARATE_ARM)
                left = None if arm == JOINT_ARM else versus(runs, experiment, plant, JOINT_ARM, arm)
                n = counts.loc[(experiment, plant, arm)]
                L.append(f"| {RUNS[experiment]} | {PLANT[plant]} | {name} | {n.refused_steps / n.tenant_steps:.1%} | "
                         f"{n.refused_steps / n.refusals:.1f} | {mean[arm]:.4f} | "
                         f"{(mean[SEPARATE_ARM] - mean[arm]) / (mean[SEPARATE_ARM] - mean[JOINT_ARM]):.0%} | "
                         f"{_cells(gained)} | {_cells(left)} |")
    return [*L, ""]


def rule_table(runs: pd.DataFrame) -> list[str]:
    """What the campaigns' separate searches owe to staying put where that scores better."""
    L = ["| campaign | runs | plant | joint minus separate search | % | joint minus separate search without the rule "
         "| % | separate search with the rule minus without | % |", "|---|---|---|---|---:|---|---:|---|---:|"]
    for experiment, pair in reruns.ARMS.items():
        joint, separate, always = *pair, reruns.ALWAYS[pair]
        for plant in reruns.PLANTS:
            cells = " | ".join(_cells(versus(runs, experiment, plant, a, b))
                               for a, b in ((joint, separate), (joint, always), (separate, always)))
            L.append(f"| {CAMPAIGN[experiment]} | {RUNS[experiment]} | {PLANT[plant]} | {cells} |")
    return [*L, ""]


def work_table(runs: pd.DataFrame, counts: pd.DataFrame) -> list[str]:
    """Joint against separate search as a refused request leaves less of its work on the replicas."""
    L = ["| share of its work a refused request leaves | tenant-steps refused, joint | separate | "
         "joint minus separate, J_L | % |", "|---:|---:|---:|---|---:|"]
    experiment = reruns.BETWEEN_ON
    for plant, work in reruns.WORK.items():
        refused = " | ".join(f"{_share(counts, experiment, plant, arm):.1%}" for arm in reruns.CORRECTED)
        L.append(f"| {work:.2f} | {refused} | {_cells(versus(runs, experiment, plant, JOINT_ARM, SEPARATE_ARM))} |")
    return [*L, ""]


def penalty_table(runs: pd.DataFrame, counts: pd.DataFrame) -> list[str]:
    """Joint against separate search as a change of a knob costs the controller more."""
    L = ["| switching penalty, in replicas for one interval | tenant-steps refused, joint | separate | "
         "replicas while serving, separate | joint minus separate, J_L | % |", "|---:|---:|---:|---:|---|---:|"]
    experiment = reruns.BETWEEN_ON
    for steps, (joint, separate) in {0.5: reruns.CORRECTED, **reruns.KEEPERS}.items():
        refused = " | ".join(f"{_share(counts, experiment, 'light', arm):.1%}" for arm in (joint, separate))
        n = counts.loc[(experiment, "light", separate)]
        L.append(f"| {steps:.2f} | {refused} | {n.replicas_serving / (n.tenant_steps - n.refused_steps):.1f} | "
                 f"{_cells(versus(runs, experiment, 'light', joint, separate))} |")
    return [*L, ""]


def _cause_sentence(counts: pd.DataFrame) -> str:
    n = sum(counts.loc[(experiment, "light", SEPARATE_ARM)] for experiment in reruns.OTHER_WAYS_ON)
    return ("In LEVEL's four sets of runs with light refusals, the replicas alone would add replicas in "
            f"{n.begun_adding_replicas / n.begun:.1%} of the steps in which a refusal begins, and drop some in "
            f"{n.clash_dropping_replicas / n.clash:.1%} of those in which the tier alone would serve again.")


def section(runs: pd.DataFrame, before: pd.DataFrame) -> list[str]:
    (compared, differ), counts = gate(runs, before), totals(runs)
    return ["## 19. Why separate search refuses more", "",
            "In section 15 light refusals make joint search worth more for one controller, LEVEL's. This section "
            f"looks at the refusals themselves (`exploratory_refusals.py`, {len(runs):,} runs on the AI design "
            "points). LEVEL's controller pays, for a change of one knob, half of what a replica costs per interval, "
            "so it drops a replica as soon as the load no longer needs it. The other two, JOINTNESS's published "
            "controller and LEVEL2's, pay the published penalty, more than the two replicas a step may drop would "
            "save, and keep them. *Separate* search lets every knob answer the state before the step and carries the "
            "answers out together, unless staying put scores better. Every campaign's runs are scored by its own "
            "objective: J, which sends no bill for a refused request, for JOINTNESS, and J_L for the others.", "",
            f"**Validity gate: {'HOLDS' if not differ else 'FAILS'}.** The runs that repeat earlier ones, against the "
            f"campaigns' exports and sections 14 and 15: {compared:,} metric values compared, {differ} differ.", "",
            *_refusal_table(counts),
            "At every tenant-step that separate search refuses, three searches were asked what they would do from "
            "the same state, with the same forecast and the other tenants as planned: a joint one, the tier alone "
            "and the replicas alone. Shares of the refused tenant-steps, by what a joint search would do:", "",
            *_cause_table(counts), _cause_sentence(counts), "",
            "### Other ways of deciding", "",
            "LEVEL's controller, with nothing changed but how it decides its knobs. No campaign ran the ways other "
            "than separate and joint search. Going round, each knob sees what the ones before it have just decided; "
            "only joint search weighs a move of two knobs.", "", *ways_table(runs, counts),
            "### Staying put", "",
            "The separate searches of the three campaigns move a tenant only where the answers together score better "
            "than staying. JOINTNESS's protocol, which describes the search, does not mention the rule, and it takes "
            "a comparison of whole plans, which loops on their own could not make. The separate searches again "
            "without it, on the AI design points:", "",
            *rule_table(runs),
            "### How light a refusal must be", "",
            "LEVEL's two searches on the main matrix, as a refused request leaves less of its work on the replicas:",
            "", *work_table(runs, counts),
            "### How easily a controller lets its replicas go", "",
            "LEVEL's and LEVEL2's controllers differ in one number, the penalty for changing a knob: half of what "
            "a replica costs per interval, and 3.75 times that cost. A step may drop two replicas, which saves two, so "
            "if the account above is right the difference between the searches has to go between 1.5 and 2.5. We wrote "
            "that down before these runs. LEVEL's two searches on the main matrix, with light refusals:", "",
            *penalty_table(runs, counts)]
