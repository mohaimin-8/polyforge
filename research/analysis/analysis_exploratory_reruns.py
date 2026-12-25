"""EXPLORATORY_RERUNS.md: the re-runs and re-scorings the manuscripts quote as exploratory.

Built from committed files only: the re-runs of exploratory_reruns.py,
exploratory_level.py, exploratory_width.py, exploratory_dose.py,
exploratory_refusals.py and exploratory_knobs.py (metrics_exploratory_reruns,
_level, _width, _dose, _refusals and _knobs.csv.gz in eval/results/), the registered
exports of JOINTNESS, HELDOUT, SHED_ACCOUNTING, LEVEL, LEVEL_LAG, LEVEL2 and WIDTH,
programme 2's dose-response pilot, comparator campaigns and specification curve, and
the 96 BurstGPT windows. Sections 15 to 20 are written by
analysis_exploratory_level.py, exploratory_workloads.py,
analysis_exploratory_width.py, analysis_exploratory_dose.py,
analysis_exploratory_refusals.py and analysis_exploratory_knobs.py.

EXPLORATORY: no protocol, no test, no verdict. Intervals are the campaigns'
own: the mean paired difference per design point, 95% bootstrap, imported from
the frozen scorer.

    python analysis_exploratory_reruns.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analysis_exploratory_dose as dose  # noqa: E402
import analysis_exploratory_knobs as knob_work  # noqa: E402
import analysis_exploratory_level as level_field  # noqa: E402
import analysis_exploratory_refusals as why_refused  # noqa: E402
import analysis_exploratory_width as step_width  # noqa: E402
import analysis_level as level  # noqa: E402
import exploratory_reruns as reruns  # noqa: E402
import exploratory_workloads as demand  # noqa: E402
import model  # noqa: E402
from analysis_fair_j import BOOT_N, BOOT_SEED, DESIGN, superiority  # noqa: E402
from analysis_shed_pooled import recover  # noqa: E402
from harness import trace_workloads  # noqa: E402
from stats import composite_objective, record_path  # noqa: E402

RESULTS = HERE.parents[1] / "eval" / "results"
RECORD = "EXPLORATORY_RERUNS.md"
TREATMENT, DECOUPLED, FLOOR = "jcac_converged", "jcac_decoupled", "jcac_tier_floor"
STACK, CAPPED = "layered_small_tuned", reruns.CAPPED
CAPPED_RETUNED = "layered_small_level_capped"    # LEVEL's: re-tuned under the caps
LEVEL_RUNS = (("main matrix", "metrics_matrix_level.csv.gz"),
              ("main matrix, replicas one interval late", "metrics_matrix_level_lag.csv.gz"),
              ("held-out workloads", "metrics_matrix_level_heldout.csv.gz"))
KEYS = ["system", *DESIGN, "rep"]
SIZES = ("small", "medium", "large")
Z_POWER_80 = 1.959964 + 0.841621          # two-sided 5%, power 0.8
SMALL_TIER_USD = 1.0e-4                    # the registered price of a small-tier miss
STEP_HOURS = model.CONTROL_INTERVAL_S / 3600.0
NAMES = {TREATMENT: "joint controller", DECOUPLED: "decoupled search", FLOOR: "never sheds (registered)",
         "hpa_fair_capped": "HPA, capped", "keda_fair_capped": "KEDA, capped",
         STACK: "cheapest-tier stack (registered, no caps)", CAPPED: "cheapest-tier stack held to the caps",
         "layered_costaware_tuned": "cost-aware stack", "static_share": "static share",
         reruns.HOLDING: "never sheds, holds", reruns.HALF_PENALTY: "joint controller, penalty 0.0067"}
COMPARATORS = ("hpa_fair_capped", "keda_fair_capped", "static_share", STACK)
PLANNERS = (("as registered", ""), ("the score's fairness weight", "_score_gamma"),
            ("the score's fairness weight and violation term", "_score_terms"))
REFUSAL_HEADING = "### The four ways to count a refused request"
REFUSAL_COUNTS = ("full work, not billed (registered)", "full work, billed",
                  "a twentieth of the work, not billed", "a twentieth of the work, billed")


# --- Inputs -----------------------------------------------------------------

def _read(name: str) -> pd.DataFrame:
    frame = pd.read_csv(RESULTS / name, float_precision="round_trip")
    return frame.assign(J=composite_objective(frame))


def load_reruns() -> pd.DataFrame:
    return _read(reruns.CSV.name)


def gate(rows: pd.DataFrame) -> tuple[int, int]:
    """(values compared, values that differ) between the `usage` runs and the
    registered JOINTNESS export."""
    pairs = rows[rows.part == "usage"].merge(
        _read("metrics_matrix_jointness.csv.gz"), on=KEYS, suffixes=("", "_registered"), validate="1:1")
    differ = sum(int((pairs[m] != pairs[f"{m}_registered"]).sum()) for m in reruns.METRICS)
    return len(pairs) * len(reruns.METRICS), differ


def is_ai(frame: pd.DataFrame) -> pd.Series:
    return ~frame.workload.str.contains("crud")


# --- Contrasts --------------------------------------------------------------

def points(frame: pd.DataFrame, arm: str, column: str = "J") -> pd.Series:
    return frame[frame.system == arm].groupby(DESIGN)[column].mean().sort_index()


def contrast(a: pd.Series, b: pd.Series) -> dict:
    """a - b over the design points both have; share = of b's mean."""
    diff = (a - b).dropna()
    return {**superiority(diff.to_numpy()), "share": float(diff.mean() / b[diff.index].mean()),
            "sd": float(diff.std(ddof=1))}


def cells(label: str, r: dict) -> str:
    return (f"| {label} | {r['n']} | {r['mean']:+.4f} | [{r['ci'][0]:+.4f}, {r['ci'][1]:+.4f}] | "
            f"{r['share']:+.1%} |")


HEAD = ["| {} | design points | ΔJ | 95% CI | % of the comparator's J |", "|---|---:|---:|---|---:|"]


def table(first_column: str, rows: list[tuple[str, dict]]) -> list[str]:
    return [HEAD[0].format(first_column), HEAD[1], *[cells(label, r) for label, r in rows], ""]


def by_size(a: pd.Series, b: pd.Series) -> list[tuple[str, dict]]:
    size = a.index.get_level_values("cluster_size")
    return [(f"{name} cluster", contrast(a[size == name], b[b.index.get_level_values("cluster_size") == name]))
            for name in SIZES]


# --- Sections ---------------------------------------------------------------

def level_table() -> list[str]:
    """The same pair in LEVEL's registered runs, by LEVEL's scorer: J, and J_L,
    which bills every refused request at the small tier's price."""
    L = ["| LEVEL runs | design points | ΔJ | 95% CI | ΔJ_L | 95% CI |", "|---|---:|---:|---|---:|---|"]
    for label, name in LEVEL_RUNS:
        frame = level.prepare(_read(name))
        pair = [contrast(points(frame, TREATMENT, m), points(frame, CAPPED_RETUNED, m)) for m in ("J", "J_L")]
        L.append(f"| {label} | {pair[0]['n']} | " + " | ".join(
            f"{r['mean']:+.4f} ({r['share']:+.1%}) | [{r['ci'][0]:+.4f}, {r['ci'][1]:+.4f}]" for r in pair) + " |")
    return [*L, ""]


def section_caps(rows: pd.DataFrame, main: pd.DataFrame, unseen: pd.DataFrame) -> list[str]:
    capped = rows[rows.part == "caps"]
    held_main = capped[~capped.workload.str.startswith("mmpp")]
    held_unseen = capped[capped.workload.str.startswith("mmpp")]
    joint, stack = points(main, TREATMENT), points(held_main, CAPPED)
    L = ["## 1. The cheapest-tier stack held to the cluster caps", "",
         "The registered stack (JN-B1, HO-B1) ignores the replica and cache caps that bind the joint "
         "controller. Here the wrapper that caps HPA and KEDA caps it too; its targets were not re-tuned. "
         "ΔJ = joint controller minus stack.", ""]
    L += table("runs", [("JOINTNESS, all", contrast(joint, stack)), *by_size(joint, stack),
                        ("HELDOUT, all", contrast(points(unseen, TREATMENT), points(held_unseen, CAPPED)))])
    L += ["A check on other seeds, with the stack re-tuned under the caps: LEVEL's registered runs hold both arms "
          "(the published joint controller and `layered_small_level_capped`). LEVEL registered no test of this "
          "pair. J_L is J with every refused request billed at the small tier's price.", "", *level_table()]
    usage = pd.concat([rows[(rows.part == "usage")], held_main])
    L += ["Replicas and cache against the caps, over every scored step of the JOINTNESS runs:", "",
          "| arm | cluster | replica cap | mean replicas | steps above the replica cap | "
          "steps above the cache cap |", "|---|---|---:|---:|---:|---:|"]
    for arm in (STACK, CAPPED, TREATMENT):
        for size in SIZES:
            s = usage[(usage.system == arm) & (usage.cluster_size == size)]
            steps = s.steps.sum()
            L.append(f"| {NAMES[arm]} | {size} | {s.replica_cap.iloc[0]} | {s.replica_steps.sum() / steps:.1f} | "
                     f"{s.replica_cap_broken.sum() / steps:.1%} | {s.cache_cap_broken.sum() / steps:.1%} |")
    return [*L, ""]


def section_coordination(main: pd.DataFrame) -> list[str]:
    joint, apart = points(main, TREATMENT), points(main, DECOUPLED)
    ai = ~joint.index.get_level_values("workload").str.contains("crud")
    small = joint.index.get_level_values("cluster_size") == "small"
    whole = contrast(joint, apart)
    smallest = Z_POWER_80 * whole["sd"] / np.sqrt(whole["n"])
    return ["## 2. Coordination where the AI knobs act", "",
            "The registered JOINTNESS runs, joint minus decoupled search, by subset of design points.", "",
            *table("design points", [("all", whole), ("with AI traffic", contrast(joint[ai], apart[ai])),
                                     ("with AI traffic, small cluster",
                                      contrast(joint[ai & small], apart[ai & small]))]),
            f"The smallest difference this contrast detects (two-sided 5%, power 0.8, {whole['n']} design "
            f"points) is {smallest:.4f}; the registered margin is 0.025.", ""]


def section_change(rows: pd.DataFrame, part: str, title: str, text: str) -> list[str]:
    frame = rows[rows.part == part]
    joint = points(frame, TREATMENT)
    arms = [arm for arm in NAMES if arm in set(frame.system) and arm != TREATMENT]
    return [title, "", text + " ΔJ = joint controller minus comparator.", "",
            *table("comparator", [(NAMES[arm], contrast(joint, points(frame, arm))) for arm in arms])]


def billed(frame: pd.DataFrame, price: float) -> pd.DataFrame:
    """A copy whose cost charges every shed request `price`."""
    return frame.assign(total_cost_usd=frame.total_cost_usd + price * frame.shed)


def larger_tier_share(rows: pd.DataFrame, part: str) -> str:
    """Share of tenant-steps on a tier above small, over the arms of a part."""
    s = rows[rows.part == part].groupby("system")[["steps_mid", "steps_large", "tenant_steps"]].sum()
    share = (s.steps_mid + s.steps_large) / s.tenant_steps
    used = [f"{NAMES[arm]} {share[arm]:.1%}" for arm in NAMES if arm in share.index and share[arm] > 0]
    return ", ".join(used) if used else "no arm on any"


def section_both(rows: pd.DataFrame) -> list[str]:
    tiers = "; ".join(f"section {n}, {larger_tier_share(rows, part)}"
                      for n, part in ((3, "latency"), (4, "price"), (5, "both")))
    return [*section_change(
        rows, "both", "## 5. The monotone latency row and the measured price ladder together",
        "Sections 3 and 4 change one thing each; this changes both, to tell what the price ladder's effect "
        "owes to the slow small tier."),
        f"Tenant-steps on a tier above small: {tiers}. An arm that never buys a larger tier never pays its price, "
        "so the ladder cannot matter there.", ""]


def cost_cells(frame: pd.DataFrame, arm: str) -> str:
    """The joint controller's paired cost difference to `arm`, as two cells."""
    c = contrast(points(frame, TREATMENT, "total_cost_usd"), points(frame, arm, "total_cost_usd"))
    return f"{c['mean']:+.3f} [{c['ci'][0]:+.3f}, {c['ci'][1]:+.3f}] | {c['share']:+.1%}"


def served_and_billed() -> tuple[pd.DataFrame, pd.DataFrame]:
    """SA's re-run of JOINTNESS as scored, and with every shed request billed."""
    served = recover(_read("metrics_shed_jointness.csv.gz"))
    frame = billed(served, SMALL_TIER_USD)
    return served, frame.assign(J=composite_objective(frame))


def section_billed() -> list[str]:
    served, frame = served_and_billed()
    joint = points(frame, TREATMENT)
    arms = ("hpa_fair_capped", "keda_fair_capped", "static_share", STACK)
    return ["## 6. Every shed request billed at the cheapest tier's price", "",
            f"The registered JOINTNESS runs (their re-run SA counts the shed requests), with ${SMALL_TIER_USD:g} "
            "added to an arm's cost per request it left unanswered. ΔJ = joint controller minus comparator.", "",
            *table("comparator", [(NAMES[arm], contrast(joint, points(frame, arm))) for arm in arms]),
            "The joint controller's cost per run minus the comparator's ($, 95% CI, % of the comparator's cost):", "",
            "| comparator | as registered | % | sheds billed | % |", "|---|---:|---:|---:|---:|",
            *[f"| {NAMES[arm]} | {cost_cells(served, arm)} | {cost_cells(frame, arm)} |" for arm in arms], ""]


def holding_everywhere(rows: pd.DataFrame, main: pd.DataFrame) -> pd.DataFrame:
    """The holding variant on all 60 design points: its own runs where there
    is AI traffic, the registered variant's where there is none, because the
    fallback, the only thing that differs, never fired there."""
    no_ai = main[(main.system == FLOOR) & ~is_ai(main)]
    if no_ai.plan_fallback_share.any():
        raise ValueError("the fallback fired on a design point without AI traffic: run that point too")
    return pd.concat([rows[rows.part == "fallback"], no_ai.assign(system=reruns.HOLDING)])


def section_fallback(rows: pd.DataFrame, main: pd.DataFrame) -> list[str]:
    held, hpa = holding_everywhere(rows, main), "hpa_fair_capped"
    variants = ((held, reruns.HOLDING), (main, FLOOR))
    contrasts = [(f"{NAMES[arm]} minus {NAMES[other]}, {where}",
                  contrast(points(f[mask(f)], arm), points(main[mask(main)], other)))
                 for where, mask in (("all points", lambda f: f.rep >= 0), ("AI points", is_ai))
                 for f, arm in variants for other in (TREATMENT, hpa)]
    own = contrast(points(held, reruns.HOLDING), points(main, FLOOR))
    own_ai = contrast(points(held[is_ai(held)], reruns.HOLDING), points(main[is_ai(main)], FLOOR))
    L = ["## 7. Never shedding, with a fallback that holds", "",
         "When no candidate fits the budget, the registered never-shedding variant cuts two replicas and a "
         "cache level and still serves over budget. Here it keeps its configuration instead. Without AI traffic "
         "the fallback never fires, so those 24 design points are the registered variant's own runs.", "",
         *table("contrast", [("holds minus registered variant, all points", own),
                             ("holds minus registered variant, AI points", own_ai), *contrasts]),
         "| arm | cost, all points | against the joint controller | mean violation, all points | "
         "cost, AI points | against the joint controller |", "|---|---:|---:|---:|---:|---:|"]
    joint = [points(f, TREATMENT, "total_cost_usd").mean() for f in (main, main[is_ai(main)])]
    for f, arm in (*variants, (main, TREATMENT), (main, hpa)):
        cost = [points(g, arm, "total_cost_usd").mean() for g in (f, f[is_ai(f)])]
        L.append(f"| {NAMES[arm]} | ${cost[0]:.3f} | {cost[0] / joint[0] - 1:+.1%} | "
                 f"{points(f, arm, 'mean_violation').mean():.4f} | ${cost[1]:.3f} | {cost[1] / joint[1] - 1:+.1%} |")
    return [*L, ""]


def section_penalty(rows: pd.DataFrame, main: pd.DataFrame) -> list[str]:
    half, published = rows[rows.part == "penalty"], rows[(rows.part == "usage") & (rows.system == TREATMENT)]
    L = ["## 8. The switching penalty at half a replica-step", "",
         "The joint controller charges 0.05 per knob it changes. The corrected value the code documents is half "
         "a replica-step, 0.0067.", "",
         *table("contrast", [("penalty 0.0067 minus 0.05",
                              contrast(points(half, reruns.HALF_PENALTY), points(main, TREATMENT)))]),
         "| penalty | replica increases per run | decreases per run |", "|---|---:|---:|"]
    for label, s in (("0.05 (registered)", published), ("0.0067", half)):
        L.append(f"| {label} | {s.replica_ups.mean():.1f} | {s.replica_downs.mean():.1f} |")
    return [*L, ""]


def bill(usage: pd.DataFrame) -> pd.DataFrame:
    """The runs with their bill split (USD) and the AI requests they answered."""
    replica = model.REPLICA_COST_USD_HR * STEP_HOURS * usage.replica_steps
    cache = model.MEM_COST_USD_GB_HR / 1024.0 * STEP_HOURS * usage.cache_mb_steps
    return usage.assign(replica_usd=replica, cache_usd=cache, model_usd=usage.total_cost_usd - replica - cache,
                        served=usage.ai_requests * (1.0 - usage.ai_shed_request_share))


def per_thousand(frame: pd.DataFrame, column: str = "total_cost_usd") -> float:
    """USD per 1,000 AI requests answered, all requests of all runs pooled."""
    return 1000.0 * frame[column].sum() / frame.served.sum()


def section_usage(rows: pd.DataFrame) -> list[str]:
    usage = bill(rows[rows.part == "usage"])
    ai = usage[is_ai(usage)]
    ai = ai.assign(ratio=1000.0 * ai.total_cost_usd / ai.served)
    L = ["## 9. What the arms buy", "",
         "The 36 design points with AI traffic. Cost per 1,000 AI requests that a model or the cache answered: "
         "all requests of all runs pooled, the model spend in it, the mean of the design points' own ratios, and "
         "the small cluster pooled.", "",
         "| arm | pooled | model spend | mean over points | small cluster | cache per tenant (MB) | tier none | "
         "small | mid | large |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for arm in reruns.MAIN_ARMS:
        s = ai[ai.system == arm]
        shares = " | ".join(f"{s[f'steps_{tier}'].sum() / s.tenant_steps.sum():.1%}" for tier in reruns.TIERS)
        L.append(f"| {NAMES[arm]} | {per_thousand(s):.4f} | {per_thousand(s, 'model_usd'):.4f} | "
                 f"{points(ai, arm, 'ratio').mean():.4f} | {per_thousand(s[s.cluster_size == 'small']):.4f} | "
                 f"{s.cache_mb_steps.sum() / s.tenant_steps.sum():.0f} | {shares} |")
    joint, total = usage[usage.system == TREATMENT], usage.total_cost_usd.sum()
    tiers = {tier: joint[f"steps_{tier}"].sum() / joint.tenant_steps.sum() for tier in reruns.TIERS}
    return [*L, "", "Over all 60 design points the joint controller's tenant-steps were "
            f"{tiers['small']:.1%} on the small tier, {tiers['mid']:.1%} on mid, {tiers['large']:.1%} on large and "
            f"{tiers['none']:.1%} shed. Of the five arms' whole bill, cache memory is "
            f"{usage.cache_usd.sum() / total:.2%} and replicas are {usage.replica_usd.sum() / total:.1%}; the rest "
            "is model spend.", ""]


def section_causes(rows: pd.DataFrame) -> list[str]:
    s = rows[(rows.part == "usage") & (rows.system == TREATMENT)]
    s = s[is_ai(s)]
    forced, chosen = s.shed_forced.sum(), s.shed_chosen.sum()
    return ["## 10. Why the joint controller shed", "",
            "Forced: no candidate on a real tier fitted the tenant's budget and the cluster caps. Chosen: one did, "
            "and the search preferred to shed. The 36 design points with AI traffic.", "",
            "| tenant-steps shed | forced | chosen | forced share |", "|---|---:|---:|---:|",
            f"| all | {forced:,} | {chosen:,} | {forced / (forced + chosen):.0%} |",
            f"| premium tenants | {s.shed_forced_premium.sum():,} | {s.shed_chosen_premium.sum():,} | "
            f"{s.shed_forced_premium.sum() / (s.shed_forced_premium.sum() + s.shed_chosen_premium.sum()):.0%} |", ""]


# --- What a budget can serve on the BurstGPT windows ------------------------

def _chat_miss_share() -> float:
    """Misses per chat request with the largest cache one tenant may hold."""
    return 1.0 - model.hit_rate(max(model.CACHE_LEVELS_MB)) * model.CACHEABLE_FRACTION["chat"]


def affordable_chat_rps(hourly_budget_usd: float) -> float:
    """The chat rate one interval of the budget pays for on the small tier,
    with the largest cache and a single replica."""
    infra = (model.REPLICA_COST_USD_HR + max(model.CACHE_LEVELS_MB) / 1024.0 * model.MEM_COST_USD_GB_HR) * STEP_HOURS
    return (hourly_budget_usd * STEP_HOURS - infra) / (
        model.CONTROL_INTERVAL_S * _chat_miss_share() * model.TIER_COST_USD_PER_REQ["small"])


def window_rates() -> np.ndarray:
    """Chat requests per second: windows x intervals x tenants."""
    windows = (trace_workloads._payload(name) for name in trace_workloads.names())
    return np.stack([[[bucket[tenant]["rps"].get("chat", 0.0) for tenant in w["tenant_ids"]]
                      for bucket in w["buckets"]] for w in windows])


def section_budget(hourly_budget_usd: float = 5.0) -> list[str]:
    limit, rates = affordable_chat_rps(hourly_budget_usd), window_rates()
    above = rates > limit
    means = rates.mean(axis=(1, 2))
    heavy = np.sort(means[means > limit])
    share = rates[above].sum() / rates.sum()
    return ["## 11. What the budget can serve on the BurstGPT windows", "",
            f"Every tenant of the BurstGPT campaign has ${hourly_budget_usd:g} an hour. On the small tier, with the "
            f"largest cache and one replica, that pays for {limit:.1f} chat requests per second.", "",
            f"- windows whose average tenant asks for more: {len(heavy)} of {len(means)} (their averages: "
            f"{heavy.min():.0f} to {heavy.max():.0f} requests per second per tenant)",
            f"- the highest rate of one tenant in one interval: {rates.max():.0f} requests per second",
            f"- tenant-intervals above the limit: {above.mean():.1%}, carrying {share:.1%} of all requests",
            f"- requests that no arm can answer if it keeps this budget in every interval and sheds whole "
            f"intervals: at least {share * _chat_miss_share():.1%} (the cache answers the rest)", ""]


def section_protocol(rows: pd.DataFrame) -> list[str]:
    """Where this record differs from the evidence PREREG_LEVEL.md cites."""
    served, frame = served_and_billed()
    small = rows[(rows.part == "usage") & (rows.system == STACK) & (rows.cluster_size == "small")]
    steps = small.steps.sum()
    share = "; ".join(NAMES[arm] + ": " + " to ".join(
        f"{contrast(points(f, TREATMENT, 'total_cost_usd'), points(f, arm, 'total_cost_usd'))['share']:+.1%}"
        for f in (served, frame)) for arm in ("hpa_fair_capped", "keda_fair_capped", "static_share", STACK))
    return ["## 12. Two sentences of `PREREG_LEVEL.md`", "",
            "Section 1 of that protocol motivates the campaign with measurements of the audit of 2026-11-09, whose "
            "scripts were never committed. This record measures the same things from committed files. The protocol's "
            "text is registered and stays as it is; two of its sentences come out differently here, and neither "
            "enters a verdict:", "",
            "- \"billing refused requests at the small-tier price erased every dollar advantage\": most of each, but "
            f"not all. The joint controller's cost against the comparator's, as registered and then billed: {share} "
            "(section 6);",
            "- \"about 48 replicas against the small cluster's cap of 24 on every step\": "
            f"{small.replica_steps.sum() / steps:.0f} on average, up to {small.max_replicas.max()}, and above the cap "
            f"on {small.replica_cap_broken.sum() / steps:.1%} of steps (section 1).", ""]


# --- Where the planner and the plant differ from what a reader may assume ----

def check_never_refuse(frame: pd.DataFrame, arms: tuple[str, ...]) -> None:
    """What a refused request costs the replicas can change nothing for an arm
    that refuses none: only then do its registered runs stand."""
    refusing = set(frame[frame.tier_none_step_share > 0].system)
    for arm in arms:
        if arm in refusing:
            raise ValueError(f"{arm} refuses requests: run it again too")


def against_comparators(label: str, joint: pd.Series, main: pd.DataFrame) -> list[tuple[str, dict]]:
    return [(f"{label} minus {NAMES[arm]}", contrast(joint, points(main, arm))) for arm in COMPARATORS]


def with_ai(series: pd.Series) -> pd.Series:
    return series[~series.index.get_level_values("workload").str.contains("crud")]


def outcomes(label: str, frame: pd.DataFrame, arm: str) -> str:
    s = frame[frame.system == arm]
    return (f"| {label} | {s.J.mean():.4f} | {s.total_cost_usd.mean():.3f} | {s.mean_violation.mean():.4f} | "
            f"{s.mean_jain.mean():.4f} | {s.tier_none_step_share.mean():.1%} |")


OUTCOMES = ["| {} | J | cost ($) | mean violation | mean Jain index | tenant-steps shed |",
            "|---|---:|---:|---:|---:|---:|"]


def section_score(rows: pd.DataFrame, main: pd.DataFrame) -> list[str]:
    runs = pd.concat([main, rows[rows.part.isin(("fairness", "score"))]])
    joint, apart = ({label: points(runs, f"{arm}{suffix}") for label, suffix in PLANNERS} for arm in reruns.SEARCHES)
    published, *changed = joint
    moved = [(f"{label}, {where}", contrast(pick(joint[label]), pick(joint[published])))
             for label in changed for where, pick in (("all points", lambda s: s), ("AI points", with_ai))]
    gains = [(f"{label}, {where}", contrast(pick(joint[label]), pick(apart[label])))
             for label in joint for where, pick in (("all points", lambda s: s), ("AI points", with_ai))]
    return ["## 13. The planner given the score's own terms", "",
            "The planner's objective and the score J share their terms, not their weights. The planner sums cost and "
            f"overshoot over the {reruns.TENANTS} tenants and adds its fairness term once; J averages all three. The "
            f"planner's fairness weight is therefore 1/{reruns.TENANTS} of the one J implies. It also takes the "
            "logarithm of the latency excess where J takes the violation capped at 1. Here both searches plan first "
            "with the score's fairness weight, then with its violation term as well. ΔJ = that planner minus the "
            "registered one.", "", *table("joint search planning with", moved),
            OUTCOMES[0].format("joint search planning with"), OUTCOMES[1],
            *[outcomes(label, runs, f"{TREATMENT}{suffix}") for label, suffix in PLANNERS], "",
            "Coordination, joint minus decoupled search, both planning with the same terms:", "",
            *table("both planning with", gains),
            "Against the comparators' registered runs:", "",
            *table("joint search with", [row for label in joint
                                         for row in against_comparators(label, joint[label], main)])]


def with_shed_counts(frame: pd.DataFrame) -> pd.DataFrame:
    """The runs with the number of AI requests no model and no cache answered."""
    return frame.assign(shed=frame.ai_requests * frame.ai_shed_request_share)


def refusal_counts(rows: pd.DataFrame, main: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Both searches' runs under each of the four ways to count a refused request."""
    light = with_shed_counts(rows[rows.part == "refused"])
    dear = billed(light, SMALL_TIER_USD)
    return dict(zip(REFUSAL_COUNTS, (main, served_and_billed()[1], light,
                                     dear.assign(J=composite_objective(dear))), strict=True))


def refusal_table(rows: pd.DataFrame, main: pd.DataFrame) -> list[str]:
    """The joint controller against each arm under the four counts. An arm that
    refuses nothing is the same run in all four."""
    capped = rows[(rows.part == "caps") & ~rows.workload.str.startswith("mmpp")]
    if capped.steps_none.any():
        raise ValueError(f"{CAPPED} refuses requests: run it again too")
    ways = refusal_counts(rows, main)
    rivals = {NAMES[arm]: [points(main, arm)] * len(ways) for arm in COMPARATORS}
    rivals = {**rivals, NAMES[CAPPED]: [points(capped, CAPPED)] * len(ways),
              NAMES[DECOUPLED]: [points(frame, DECOUPLED) for frame in ways.values()]}
    joint = [points(frame, TREATMENT) for frame in ways.values()]
    L = [f"| joint controller minus | {' | '.join(ways)} |", "|---|" + "---:|" * len(ways)]
    for name, others in rivals.items():
        effects = [contrast(ours, theirs) for ours, theirs in zip(joint, others, strict=True)]
        L.append(f"| {name} | " + " | ".join(
            f"{r['mean']:+.4f} ({r['share']:+.1%}) [{r['ci'][0]:+.4f}, {r['ci'][1]:+.4f}]" for r in effects) + " |")
    return [*L, ""]


def section_refused(rows: pd.DataFrame, main: pd.DataFrame) -> list[str]:
    check_never_refuse(main, COMPARATORS)
    light = rows[rows.part == "refused"]
    joint, apart = (points(light, arm) for arm in reruns.SEARCHES)
    before, before_apart = (points(main, arm) for arm in reruns.SEARCHES)
    plants = (("registered plant", main), ("refused requests take a twentieth", light))
    return ["## 14. A refused request that hardly loads the replicas", "",
            "On a step that sheds, the registered plant still charges the replicas the full work of each AI request, "
            "as if a model had answered it. Here a refused request takes a twentieth of that work, which for a chat "
            "request is the work of a CRUD read; the planner plans with the same change. The comparators never "
            "refuse a request, so their registered runs stand.", "",
            *table("contrast", [("joint search, changed minus registered plant", contrast(joint, before)),
                                ("decoupled search, changed minus registered plant", contrast(apart, before_apart)),
                                ("joint minus decoupled search, all points", contrast(joint, apart)),
                                ("joint minus decoupled search, AI points", contrast(with_ai(joint), with_ai(apart))),
                                *against_comparators("joint search", joint, main)]),
            OUTCOMES[0].format("joint search"), OUTCOMES[1],
            *[outcomes(label, frame, TREATMENT) for label, frame in plants], "",
            REFUSAL_HEADING, "",
            "What a refused request costs is counted in two places: the work it leaves on the replicas, and what the "
            "score charges for it. J as registered charges the full work and no bill. The same controller under all "
            f"four counts, the bill being the small tier's price (${SMALL_TIER_USD:g} per refused request, as in "
            "section 6); it never plans with the bill. ΔJ, its share of the comparator's J, and the 95% CI:", "",
            *refusal_table(rows, main)]


# --- The record -------------------------------------------------------------

def build(rows: pd.DataFrame) -> str:
    main, unseen = _read("metrics_matrix_jointness.csv.gz"), _read("metrics_matrix_heldout.csv.gz")
    compared, differ = gate(rows)
    level_runs, width_runs, dose_runs = level_field.load_runs(), step_width.load_runs(), dose.load_runs()
    refusal_runs, knob_runs = why_refused.load_runs(), knob_work.load_runs()
    L = ["# Exploratory re-runs and re-scorings quoted by the manuscripts", "",
         "Generated by `analysis_exploratory_reruns.py`. **Exploratory: no protocol, no test, no verdict.** "
         "`research/paper-jss/` and `research/paper-p2/` mark each of these results \"exploratory\" where they "
         "quote it. "
         f"`exploratory_reruns.py` ran {len(rows):,} simulator runs on the registered seeds of JOINTNESS and "
         f"HELDOUT (five replications), `exploratory_level.py` {len(level_runs):,} on those of LEVEL, LEVEL_LAG "
         f"and LEVEL2 (section 15), `exploratory_width.py` {len(width_runs):,} on those of WIDTH (section 17), "
         f"`exploratory_dose.py` {len(dose_runs):,} on those of programme 2's dose-response pilot (section 18), "
         f"`exploratory_refusals.py` {len(refusal_runs):,} on JOINTNESS's, LEVEL's and LEVEL2's again (section 19), "
         f"and `exploratory_knobs.py` {(knob_runs.phase != 'reference').sum():,} on those of programme 2's comparator "
         "campaigns (section 20); "
         "each part changes what its section says and nothing else. "
         "Negative ΔJ: the first arm is better. "
         f"Intervals: mean over design points, 95% bootstrap ({BOOT_N:,} resamples, seed {BOOT_SEED}).", "",
         f"**Validity gate: {'HOLDS' if not differ else 'FAILS'}.** The registered arms, run again, against their "
         f"JOINTNESS export: {compared:,} metric values compared, {differ} differ.", ""]
    L += section_caps(rows, main, unseen)
    L += section_coordination(main)
    L += section_change(rows, "latency", "## 3. A monotone agent latency row",
                        "The registered row makes agent requests slowest on the small tier (6 s, against 2.5 s on "
                        "mid and 3.5 s on large), which nothing measured supports. Here the small tier takes "
                        "0.94 s and nothing else changes.")
    L += section_change(rows, "price", "## 4. The measured GPU price ladder",
                        "The registered ladder prices a miss at 1 : 10 : 100 (small : mid : large); our GPU bench "
                        "measured 1 : 1.475 : 1.518. The comparators keep their registered tuning.")
    L += section_both(rows)
    L += section_billed()
    L += section_fallback(rows, main)
    L += section_penalty(rows, main)
    L += section_usage(rows)
    L += section_causes(rows)
    L += section_budget()
    L += section_protocol(rows)
    L += section_score(rows, main)
    L += section_refused(rows, main)
    L += level_field.section(level_runs)
    L += demand.section()
    L += step_width.section(width_runs)
    L += dose.section(dose_runs)
    L += why_refused.section(refusal_runs, why_refused.made_before(level_runs, main, rows[rows.part == "refused"]))
    L += knob_work.section(knob_runs)
    return "\n".join(L)


def main() -> int:
    out = record_path(RECORD)
    out.write_text(build(load_reruns()), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
