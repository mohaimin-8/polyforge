"""Captions of the matrix, trace and realism figures, computed from the data each figure draws.

The figures' captions used to be typed by hand. An audit on 2026-12-25 held each one to its own data and
found eight that said more, or the opposite: a tenant mix called the hardest that is not, a cache that
"declines" memory it buys, a self-calibration that "lowers" violations it raises. So names, signs and
numbers are computed here, and a builder whose sentence no longer fits the data raises instead of
printing it. The corrected readings against fair comparators are in RESULTS_EVICTION_PARITY.md,
RESULTS_FAIR_J.md and RESULTS_LEVEL.md.
"""

from __future__ import annotations

import pandas as pd

NAMES = {"jcac": "PolyForge", "hpa": "HPA", "keda": "KEDA", "firm": "FIRM", "static": "Static",
         "gptcache": "GPTCache"}
ORDER = list(NAMES)
MIX_NAMES = {"uniform": "uniform", "premium_heavy": "premium-heavy", "besteffort_heavy": "best-effort-heavy",
             "whale": "whale"}
CELL = ["workload", "tenant_mix", "cluster_size", "rep"]


def _require(holds: bool, claim: str) -> None:
    if not holds:
        raise ValueError(f"caption claim no longer holds: {claim}")


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _means(df: pd.DataFrame, by: str, metric: str) -> pd.DataFrame:
    """Mean of `metric` per system (rows) and level of `by` (columns)."""
    return df.pivot_table(index="system", columns=by, values=metric).loc[ORDER]


def front(summary: pd.DataFrame, cost: str = "total_cost_usd", harm: str = "mean_violation") -> list[str]:
    """The systems that no other system matches or beats on both axes."""
    points = summary[[cost, harm]]

    def dominated(system: str) -> bool:
        others = points.drop(system)
        no_worse = (others <= points.loc[system]).all(axis=1)
        better = (others < points.loc[system]).any(axis=1)
        return bool((no_worse & better).any())

    known = [s for s in ORDER if s in summary.index]
    return [s for s in known + [s for s in summary.index if s not in ORDER] if not dominated(s)]


def cost(summary: pd.DataFrame) -> str:
    usd = summary.total_cost_usd
    rest = usd.drop("jcac")
    _require(usd["jcac"] < rest.min(), "PolyForge has the lowest mean cost")
    return (f"PolyForge has the lowest mean cost, ${usd['jcac']:.2f} per run against ${rest.min():.2f} for "
            f"{NAMES[rest.idxmin()]}, the cheapest tuned baseline (mean ± 95% CI over all 300 matrix cells per "
            "system, log scale). As first published: every baseline here paid an eviction charge that PolyForge "
            "did not, and against HPA without it, with a cache of a fair size, the lead is gone "
            "(RESULTS_EVICTION_PARITY.md).")


def violation(summary: pd.DataFrame) -> str:
    v, usd = summary.mean_violation, summary.total_cost_usd
    _require(v["static"] == v.min() and v["firm"] == v.max(), "Static violates least and FIRM most")
    return (f"SLO violations by system (mean ± 95% CI): PolyForge's {v['jcac']:.3f} is level with the tuned HPA "
            f"({v['hpa']:.3f}) and KEDA ({v['keda']:.3f}) and below FIRM's {v['firm']:.3f}. Static, which is "
            f"over-provisioned, violates {v['static']:.3f}, at {usd['static'] / usd['jcac']:.0f} times PolyForge's "
            "cost.")


def plane(summary: pd.DataFrame) -> str:
    v, usd = summary.mean_violation, summary.total_cost_usd
    members = front(summary)
    beaten = [s for s in ORDER if s not in members]
    _require(members == ["jcac", "keda", "static"] and usd["jcac"] == usd.min(),
             "PolyForge, KEDA and Static are the front, PolyForge at its cheap end")
    return ("The cost–violation plane (means ± 95% CI), as first published. "
            f"{_join([NAMES[s] for s in members])} are on the front: PolyForge costs least, KEDA violates slightly "
            f"less ({v['keda']:.3f} against {v['jcac']:.3f}) at {usd['keda'] / usd['jcac']:.1f} times the cost, and "
            f"Static far less ({v['static']:.3f}) at {usd['static'] / usd['jcac']:.0f} times. "
            f"{_join([NAMES[s] for s in beaten])} are dominated.")


def jain_by_mix(df: pd.DataFrame) -> str:
    hardest = _means(df, "tenant_mix", "mean_jain").idxmin(axis=1)
    mix = hardest["jcac"]
    others = [NAMES[s] for s in ORDER if hardest[s] != mix]
    _require(len(others) <= 2, "one mix is the hardest for nearly every system")
    who = "every system" + (f" but {_join(others)}" if others else "")
    return (f"Fairness by tenant composition (mean ± 95% CI): the {MIX_NAMES[mix]} mix is the hardest for {who}. "
            "The figure credits no mechanism: removing PolyForge's fairness term changes no metric significantly "
            "(fig. 8).")


def hit_rate(df: pd.DataFrame) -> str:
    hit = _means(df, "workload", "cache_hit_rate")
    easy, hard = hit["ai_cacheable"], hit["ai_uncacheable"]
    _require(easy["hpa"] < easy["jcac"] < easy["static"] and hard["hpa"] < hard["jcac"] < hard["static"],
             "PolyForge's hit rate is between the fixed and the largest cache on both classes")
    return (f"Share of AI requests answered from the semantic cache: on cacheable traffic {easy['jcac']:.0%} for "
            f"PolyForge, against {easy['hpa']:.0%} for the scalers' fixed 128 MB and {easy['static']:.0%} for the "
            "largest cache (Static, GPTCache). PolyForge buys cache for uncacheable traffic too, and its share "
            f"there is {hard['jcac']:.0%}, against {hard['hpa']:.0%} and {hard['static']:.0%}.")


def cost_by_cluster(df: pd.DataFrame) -> str:
    usd = _means(df, "cluster_size", "total_cost_usd")
    _require(bool((usd.idxmin() == "jcac").all()), "PolyForge is the cheapest at every cluster size")
    widest = ((usd["large"] / usd["small"]) - 1.0).abs()
    return ("Cost against cluster headroom: PolyForge has the lowest mean cost at every size, as first published. "
            f"Between the small and the large cluster no system's cost moves by more than {widest.max():.0%} "
            f"({NAMES[widest.idxmax()]}'s, the most), because most of every bill is model calls, not replicas.")


def violation_by_workload(df: pd.DataFrame) -> str:
    v = _means(df, "workload", "mean_violation")
    _require(bool((v.idxmax(axis=1) == "agentic").all()), "agentic traffic is the hardest class for every system")
    agentic = v["agentic"]
    scalers = agentic[["hpa", "keda", "firm"]]
    _require(agentic["gptcache"] < agentic["jcac"] < scalers.min(), "only larger models do better on agentic traffic")
    return ("SLO violation by workload class (mean ± 95% CI): agentic traffic is the hardest class for every system. "
            f"The scalers stay on the small model and violate {scalers.min():.2f} to {scalers.max():.2f} there, "
            f"PolyForge {agentic['jcac']:.2f}; only the systems that run larger models do better (GPTCache "
            f"{agentic['gptcache']:.2f}, Static {agentic['static']:.2f}). The plant assumes 6 s for an agent call on "
            "the small model, a value no measurement supports.")


def adaptation(ours: pd.DataFrame, hpa: pd.DataFrame, step_s: int = 10) -> str:
    knobs = ours.groupby("step")[["replicas", "cache_mb"]].sum()
    reactive = hpa.groupby("step")[["replicas", "cache_mb"]].sum()
    tier = ours.tier.value_counts(normalize=True)
    full = knobs.eq(knobs.max())
    reached = full.idxmax()
    held = full.loc[reached.max():].all(axis=1)
    moves = int((reactive.replicas.diff().iloc[1:] != 0).sum())
    _require(reactive.cache_mb.nunique() == 1 and held.mean() > 0.95, "HPA's cache is fixed, PolyForge at its limits")
    return (f"One agentic run: PolyForge reaches the cluster's {knobs.replicas.max()} replicas after "
            f"{reached.replicas * step_s} s and its {knobs.cache_mb.max() / 1024:.0f} GB of cache after "
            f"{reached.cache_mb * step_s} s, from "
            f"{knobs.cache_mb.iloc[0] / 1024:.1f}, and then holds both in {int(held.sum())} of {len(held)} steps. HPA "
            f"changes its replica count in {moves} of {len(reactive) - 1} steps and never its "
            f"{reactive.cache_mb.iloc[0] / 1024:.0f} GB of cache. What PolyForge still moves is the model tier, not "
            f"drawn: the small model on {tier['small']:.0%} of tenant-steps, the mid one on {tier['mid']:.0%}, no AI "
            f"service on {tier['none']:.0%}.")


def latency(summary: pd.DataFrame) -> str:
    crud, ai = summary.crud_p95_ms, summary.ai_p95_ms / 1000.0
    _require(crud["static"] == crud.min() and ai["static"] == ai.min(), "Static has the shortest tails")
    return ("Tail latency by traffic family (mean ± 95% CI, log): PolyForge's p95 is at the level of HPA's and "
            f"KEDA's, {crud['jcac']:.0f} ms against {crud['hpa']:.0f} and {crud['keda']:.0f} on CRUD and "
            f"{ai['jcac']:.1f} s against {ai['hpa']:.1f} and {ai['keda']:.1f} on AI traffic. Static is "
            f"{crud['jcac'] / crud['static']:.1f} and {ai['jcac'] / ai['static']:.1f} times faster.")


def incidence(summary: pd.DataFrame) -> str:
    share = summary.violation_step_share
    _require(share["keda"] < share["hpa"] < share["jcac"] < share["firm"], "PolyForge is between HPA and FIRM")
    return (f"How often a tenant is in violation, beside fig. 2's mean size: PolyForge in {share['jcac']:.0%} of "
            f"tenant-steps, more often than HPA ({share['hpa']:.0%}) and KEDA ({share['keda']:.0%}) and less often "
            f"than FIRM ({share['firm']:.0%}).")


def objective() -> str:
    return ("The composite objective (J = cost + 2·violation + 0.5·(1−Jain), normalized per tenant-step; lower is "
            "better), as first published. Against HPA without the published handicaps PolyForge's lead is gone "
            "(RESULTS_FAIR_J.md).")


def realism(df: pd.DataFrame, matrix: pd.DataFrame) -> str:
    cells = df[CELL].drop_duplicates()
    before = matrix.merge(cells, on=CELL).groupby("system").mean_violation.mean()
    after = df.groupby("system")[["mean_violation", "total_cost_usd"]].mean()
    v = after.mean_violation
    scalers = ["hpa", "keda", "firm"]
    _require(all(v[s] > before[s] for s in scalers) and v["jcac"] <= before["jcac"], "realism hurts the scalers only")
    _require(set(front(after)) == {"jcac_adaptive", "jcac", "static"}, "PolyForge's two arms and Static are the front")
    rises = "; ".join(f"{NAMES[s]} {before[s]:.3f} to {v[s]:.3f}" for s in scalers)
    return (f"Reconfiguration realism (replicas start one step late, a grown cache starts half warm, both billed at "
            f"once; {len(cells)} cells): the scalers violate more than in the same cells without it ({rises}), and "
            f"PolyForge does not ({before['jcac']:.3f} to {v['jcac']:.3f}). PolyForge, with and without "
            "self-calibration, is the cheap end of the front and Static the other end.")


def self_calibration(df: pd.DataFrame) -> str:
    pair = {s: df[df.system == s] for s in ("jcac", "jcac_adaptive")}
    v = {s: d.mean_violation.mean() for s, d in pair.items()}
    by_class = {s: d.groupby("workload").mean_violation.mean() for s, d in pair.items()}
    change = by_class["jcac_adaptive"] - by_class["jcac"]
    saved = 1.0 - pair["jcac_adaptive"].total_cost_usd.mean() / pair["jcac"].total_cost_usd.mean()
    _require(v["jcac_adaptive"] > v["jcac"] and change.drop("agentic").abs().max() < 0.001 and saved > 0,
             "self-calibration raises violation, on agentic traffic alone, and costs less")
    return (f"Self-calibration under realism raises violation: learning the effective capacity from realized against "
            f"projected load takes the mean from {v['jcac']:.3f} to {v['jcac_adaptive']:.3f}. All of the change is on "
            f"agentic traffic ({by_class['jcac']['agentic']:.3f} to {by_class['jcac_adaptive']['agentic']:.3f}); the "
            f"runs cost {saved:.0%} less.")
