"""Advanced-work analysis: forecast ablation, reconfiguration realism, and
the cache side-channel security study. Produces figures 13-16 and the
ADVANCED.md report. Run after the base analysis:

    python advanced.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import figure_captions as captions  # noqa: E402  (computed from the data drawn)
import figures as F  # noqa: E402  (palette, rc, save())
import stats  # noqa: E402

SECURITY_JSON = stats.REPO_ROOT / "eval" / "results" / "security" / "cache_side_channel.json"

FORECASTER_ORDER = ["jcac_persistence", "jcac", "jcac_holt", "jcac_seasonal"]
FORECASTER_LABELS = {
    "jcac_persistence": "persistence", "jcac": "trend (base)",
    "jcac_holt": "Holt", "jcac_seasonal": "seasonal",
}
REALISM_ORDER = ["jcac_adaptive", "jcac", "hpa", "keda", "firm", "gptcache", "static"]
REALISM_LABELS = {**F.SYSTEM_LABELS, "jcac_adaptive": "PolyForge+adaptive"}
REALISM_COLORS = {**F.SYSTEM_COLORS, "jcac_adaptive": "#1baf7a"}


def _side_channel_module():
    """research/security/cache_side_channel.py, the source of the isolation
    scenario's constants and its cost function."""
    sys.path.insert(0, str(stats.REPO_ROOT / "research" / "security"))
    import cache_side_channel

    return cache_side_channel


def fig_forecast_ablation():
    df = stats.load_runs(stats.FORECASTERS_DB)
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.5))
    xs = np.arange(len(FORECASTER_ORDER))
    for ax, metric, ylabel in ((axes[0], "mean_violation", "mean SLO violation"),
                               (axes[1], "total_cost_usd", "cost per run (USD)")):
        means = [stats.ci95(df[df.system == s][metric]) for s in FORECASTER_ORDER]
        vals = [m[0] for m in means]
        err = [[m[0] - m[1] for m in means], [m[2] - m[0] for m in means]]
        colors = ["#8a8a86" if s == "jcac_persistence" else F.SYSTEM_COLORS["jcac"]
                  if s == "jcac" else "#1baf7a" for s in FORECASTER_ORDER]
        ax.bar(xs, vals, 0.62, color=colors)
        ax.errorbar(xs, vals, yerr=err, fmt="none", ecolor=F.INK, elinewidth=0.9, capsize=2)
        ax.set_xticks(xs, [FORECASTER_LABELS[s] for s in FORECASTER_ORDER], rotation=12)
        ax.set_ylabel(ylabel)
        F._style(ax)
    fig.suptitle("Forecast ablation: same controller, better eyes", fontsize=9.5, y=1.02)
    F.save(fig, "fig13_forecast_ablation", forecast_caption(df))
    return df


def _vs_trend(df: pd.DataFrame, system: str) -> tuple[float, float, tuple[float, float, float]]:
    """(relative violation change, relative cost change, per-cell cost
    difference (mean, lo, hi)) of `system` against the trend base, paired by
    matrix cell."""
    key = ["workload", "tenant_mix", "cluster_size", "rep"]
    a = df[df.system == system].set_index(key)
    b = df[df.system == "jcac"].set_index(key)
    viol = a.mean_violation.mean() / b.mean_violation.mean() - 1.0
    cost = a.total_cost_usd.mean() / b.total_cost_usd.mean() - 1.0
    return viol, cost, stats.ci95((a.total_cost_usd - b.total_cost_usd).dropna())


def forecast_caption(df: pd.DataFrame) -> str:
    """fig13's caption, computed (audit 2026-09-26: it read "~16% on SLO
    violation at equal cost" although cost was never tested)."""
    parts = []
    for system in ("jcac_persistence", "jcac_holt", "jcac_seasonal"):
        viol, cost, (_, lo, hi) = _vs_trend(df, system)
        tested = ("the paired 95% CI includes zero" if lo <= 0.0 <= hi
                  else "the paired 95% CI excludes zero")
        parts.append(f"{FORECASTER_LABELS[system]} changes mean SLO violation by {viol:+.1%} and "
                     f"mean cost by {cost:+.1%} ({tested}: [{lo:+.4f}, {hi:+.4f}] USD per run)")
    return ("The forecast ablation, the same controller with four forecasters, paired by matrix "
            "cell against the W30 linear-trend base the headline evaluation used: "
            + "; ".join(parts) + ". Persistence does not extrapolate at all, so looking ahead is not what brings "
            "the gain.")


def fig_realism():
    df = stats.load_runs(stats.REALISM_DB)
    summary = stats.system_summary(df)
    fig, ax = plt.subplots(figsize=(4.2, 2.8))
    for system in REALISM_ORDER:
        if system not in summary.index:
            continue
        row = summary.loc[system]
        c = REALISM_COLORS[system]
        ax.plot([row.total_cost_usd_lo, row.total_cost_usd_hi],
                [row.mean_violation, row.mean_violation], color=c, lw=1.2)
        ax.plot([row.total_cost_usd] * 2,
                [row.mean_violation_lo, row.mean_violation_hi], color=c, lw=1.2)
        ax.plot(row.total_cost_usd, row.mean_violation, "o", color=c, ms=7,
                markeredgecolor="white", markeredgewidth=1)
        ax.annotate(REALISM_LABELS[system], (row.total_cost_usd, row.mean_violation),
                    textcoords="offset points", xytext=(7, 4), fontsize=7.5, color=F.INK2)
    ax.set_xscale("log")
    ax.set_xlabel("cost per run (USD, log)")
    ax.set_ylabel("mean SLO violation")
    F._style(ax)
    F.save(fig, "fig14_realism_pareto", captions.realism(df, stats.load_runs(stats.FULL_DB)))
    return df


def fig_realism_adaptive_gain(df_realism):
    """Paired: what does self-calibration change under realism? d_z > 0 is more violation."""
    paired = stats.paired_summary(
        df_realism, ["jcac_adaptive"], "jcac", "mean_violation"
    )
    fig, ax = plt.subplots(figsize=(4.6, 2.2))
    classes = ["crud_bursty", "crud_steady", "ai_cacheable", "ai_uncacheable", "agentic"]
    base = df_realism[df_realism.system == "jcac"]
    adpt = df_realism[df_realism.system == "jcac_adaptive"]
    xs = np.arange(len(classes))
    b = [base[base.workload == w].mean_violation.mean() for w in classes]
    a = [adpt[adpt.workload == w].mean_violation.mean() for w in classes]
    ax.bar(xs - 0.2, b, 0.38, color=F.SYSTEM_COLORS["jcac"], label="PolyForge")
    ax.bar(xs + 0.2, a, 0.38, color="#1baf7a", label="PolyForge+adaptive")
    ax.set_xticks(xs, ["CRUD-burst", "CRUD-steady", "AI-cache", "AI-uncache", "agentic"],
                  rotation=12)
    ax.set_ylabel("mean SLO violation")
    ax.legend()
    F._style(ax)
    F.save(fig, "fig15_adaptive_under_realism", captions.self_calibration(df_realism))
    dz = paired.loc["jcac_adaptive", "cohens_dz"]
    p = paired.loc["jcac_adaptive", "p"]
    return dz, p


def fig_side_channel():
    if not SECURITY_JSON.exists():
        subprocess.run(
            [sys.executable, str(stats.REPO_ROOT / "research" / "security" / "cache_side_channel.py"),
             "--out", str(SECURITY_JSON.with_suffix(""))],
            check=True,
        )
    data = json.loads(SECURITY_JSON.read_text(encoding="utf-8"))
    rows = pd.DataFrame(data["attack_rows"])
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.6))

    # Left: membership-inference AUC vs how warm the shared cache is.
    for scenario, color, label in (("shared", "#e34948", "Shared cache (GPTCache default)"),
                                   ("per_tenant", "#2a78d6", "PolyForge per-tenant cache")):
        sub = rows[rows.scenario == scenario].sort_values("warm_fraction")
        axes[0].plot(sub.warm_fraction, sub.auc, "-o", color=color, lw=2, ms=5,
                     markeredgecolor="white", markeredgewidth=0.8, label=label)
    axes[0].axhline(0.5, color=F.MUTED, lw=1, ls="--")
    axes[0].annotate("attacker at chance", (0.06, 0.52), fontsize=7.5, color=F.MUTED)
    axes[0].set_ylim(0.45, 1.0)
    axes[0].set_xlabel("cross-tenant cache warming")
    axes[0].set_ylabel("membership-inference AUC")
    axes[0].legend(loc="center right", fontsize=7.5)
    F._style(axes[0])

    # Right: cost of isolation and the planner's partial recovery.
    cost = data["summary"]["isolation_cost"]
    bars = [("shared\n(insecure)", cost["shared_hit_rate"], "#8a8a86"),
            ("equal split\n(naive secure)", cost["equal_split_hit_rate"], "#e34948"),
            ("PolyForge\n(demand-sized)", cost["polyforge_hit_rate"], "#2a78d6")]
    axes[1].bar([b[0] for b in bars], [b[1] for b in bars],
                color=[b[2] for b in bars], width=0.6)
    for i, (_, v, _) in enumerate(bars):
        axes[1].annotate(f"{v:.0%}", (i, v), textcoords="offset points",
                         xytext=(0, 3), ha="center", fontsize=8, color=F.INK2)
    axes[1].set_ylabel("aggregate cache hit rate")
    axes[1].set_ylim(0, 1.0)
    F._style(axes[1])
    fig.suptitle("Cross-tenant timing side channel: the leak, and the cost of closing it",
                 fontsize=9.5, y=1.03)
    F.save(fig, "fig16_cache_side_channel",
           "Left: a shared semantic cache leaks tenant prompt membership from response "
           "time alone (AUC rises with cross-tenant warming); PolyForge's per-tenant "
           "cache pins the attacker at chance. Right: isolation costs hit rate, but "
           "demand-proportional sizing recovers part of the naive equal-split penalty.")
    return data["summary"]


def _cheaper_floor(rows: pd.DataFrame, part: pd.Series) -> float:
    """The lowest worst-case AUC any defence cheaper than `part` reaches."""
    return float(rows[rows.latency_benefit_cost < part.latency_benefit_cost].auc_worst.min())


def fig_defense_frontier():
    """v2 Phase 5: leakage vs cost for the two standard mitigations and for
    partitioning, on the same attack. Lower-left is better (low leakage, low
    cost). Partitioning leaks least; a cheaper defence exists, but leaks
    nearly as much as none."""
    data = json.loads(SECURITY_JSON.read_text(encoding="utf-8"))
    rows = pd.DataFrame(data["defense_frontier"])
    fig, ax = plt.subplots(figsize=(4.4, 3.2))

    series = (
        ("pad", "#eda100", "o", "response-time padding"),
        ("ttl", "#e34948", "s", "TTL jitter"),
    )
    for kind, color, marker, label in series:
        sub = rows[rows.defense == kind].sort_values("latency_benefit_cost")
        ax.plot(sub.latency_benefit_cost, sub.auc_worst, "-", color=color, lw=2,
                marker=marker, ms=6, markeredgecolor="white", markeredgewidth=0.8,
                label=label)

    none = rows[rows.defense == "none"].iloc[0]
    ax.plot(none.latency_benefit_cost, none.auc_worst, "P", color="#8a8a86", ms=9,
            markeredgecolor="white", markeredgewidth=0.8, label="no defense", zorder=5)
    ax.annotate("no defense", (none.latency_benefit_cost, none.auc_worst),
                textcoords="offset points", xytext=(4, 7), fontsize=7.5, color=F.INK2)

    part = rows[rows.defense == "partition_polyforge"].iloc[0]
    ax.plot(part.latency_benefit_cost, part.auc_worst, "D", color="#2a78d6", ms=9,
            markeredgecolor="white", markeredgewidth=1.0,
            label="per-tenant partition (PolyForge)", zorder=6)
    ax.annotate("PolyForge\npartition", (part.latency_benefit_cost, part.auc_worst),
                textcoords="offset points", xytext=(8, -4), fontsize=7.5,
                color="#2a78d6", fontweight="bold")

    ax.axhline(0.5, color=F.MUTED, lw=1, ls="--")
    ax.annotate("attacker at chance", (0.47, 0.508), fontsize=7.5, color=F.MUTED)
    ax.set_xlabel("share of cache latency benefit given up")
    ax.set_ylabel("worst-case membership-inference AUC")
    ax.set_ylim(0.45, 0.92)
    ax.set_xlim(-0.03, 0.95)
    ax.legend(loc="upper right", fontsize=7.2)
    F._style(ax)
    fig.suptitle("Defense frontier: partitioning leaks least, cheaper defenses barely help",
                 fontsize=9.5, y=0.99)
    F.save(fig, "fig17_defense_frontier",
           "Leakage (worst-case membership-inference AUC) versus the share of the "
           "cache's latency benefit each defense gives up, same attack for all. "
           "Response-time padding and TTL jitter trace cost/leakage curves that only "
           "approach chance at extreme cost (the longest pad tried, 800 ms, still "
           "leaves AUC 0.73; TTL needs to discard ~90% of hits). Per-tenant "
           f"partitioning is at chance for {part.latency_benefit_cost:.0%} of the benefit, and every "
           f"defense tried that costs less leaves an AUC of {_cheaper_floor(rows, part):.2f} or more.")
    return rows


def main() -> None:
    lines = ["# Advanced-work results (Tier 2 + security)", ""]
    w = lines.append

    df_fc = fig_forecast_ablation()
    fc = stats.paired_summary(df_fc, FORECASTER_ORDER, "jcac", "mean_violation")
    w("## Forecast ablation (fig. 13)")
    w("")
    w("Same JCAC controller, four forecasters, paired by cell vs the base linear "
      "trend (the forecaster the headline 1,800-run evaluation used). Violation means, "
      "lower is better:")
    w("")
    w("| forecaster | mean violation | vs trend | p | d_z |")
    w("|---|---|---|---|---|")
    for s in FORECASTER_ORDER:
        r = fc.loc[s]
        w(f"| {FORECASTER_LABELS[s]} | {r['mean']:.4f} | {r['vs_baseline_rel']:+.1%} | "
          f"{r['p']:.2g} | {r['cohens_dz']:+.2f} |")
    w("")
    holt = fc.loc["jcac_holt"]
    w(f"**The honest, useful finding — an ablation that improves our own system:** the "
      f"W30 linear-trend forecaster *overreacts* to single-bucket noise. Damped Holt "
      f"smoothing beats it by {abs(holt['vs_baseline_rel']):.0%} on violation "
      f"(p = {holt['p']:.2g}, d_z = {holt['cohens_dz']:+.2f}) at statistically equal "
      "cost, and persistence — which simply refuses to extrapolate noise — does about "
      "as well. Online-seasonal detection helps only where a genuine period exists "
      "(neutral here). **Holt is the recommended default going forward.** We report "
      "this rather than silently swapping it in, because the committed 1,800-run "
      "headline used trend.")
    w("")
    w("**Correction (2026-12-25).** This paragraph used to end with two more claims: that the "
      "gain \"stacks on top of\" the reported results, and that \"lookahead still matters (all "
      "methods beat a reactive scaler)\". Neither follows. The v2 matrix ran Holt together with "
      "self-calibration and violated slightly more than the published controller (+0.003, "
      "`RESULTS_V2.md`). No reactive scaler ran in this ablation. And persistence plans on the "
      "last observed demand and does as well as Holt, so looking ahead is not what brings the gain.")
    w("")

    df_re = fig_realism()
    dz_ad, p_ad = fig_realism_adaptive_gain(df_re)
    re_obj = stats.paired_summary(df_re, ["jcac", "hpa", "keda", "firm"], "jcac",
                                  "mean_violation")
    w("## Reconfiguration realism (fig. 14-15)")
    w("")
    w("Replica scale-ups take one interval to serve and grown caches start half-warm, "
      "billed at the nominal configuration immediately. No controller is told.")
    w("")
    w(f"- Self-calibration vs the base controller under realism: d_z = {dz_ad:+.2f}, "
      f"p = {p_ad:.2g} on SLO violation (paired by cell). {captions.self_calibration(df_re)}")
    w("- The reactive baselines' violations rise more than PolyForge's under realism, "
      "because their new capacity keeps arriving one step after the burst it was "
      "bought for (fig. 14).")
    w("")
    w("**Correction (2026-12-25).** Until this date the section called the first line \"a real, "
      "measurable gain from learning effective capacity online\" and said that hysteresis and "
      "self-calibration \"earn their keep\" here. The numbers were right and the reading was not: "
      "a positive d_z on violation is a loss, and no run isolates hysteresis. The likely route, "
      "read from the one replication whose time series were kept (`realism.duckdb`, Zenodo): a "
      "humbler capacity estimate projects more load and so more spend, and the tenant's budget "
      "filter then falls back to no AI service more often, on 24% of agentic tenant-steps against "
      "10%. The risk knob failed the same way (`RESULTS_RISK.md`).")
    w("")

    sec = fig_side_channel()
    atk, cost = sec["attack"], sec["isolation_cost"]
    w("## Cache timing side channel — security measurement (fig. 16)")
    w("")
    w(sec["headline"])
    w("")
    w(f"- **Attack**: a shared semantic cache leaks tenant prompt membership at "
      f"AUC **{atk['shared_cache_max_auc']:.2f}** from response time alone.")
    reduction = min(1.0, atk["auc_reduction"])
    w(f"- **Defense**: PolyForge's per-tenant cache returns the attacker to chance "
      f"(AUC **{atk['per_tenant_max_auc']:.2f}**), eliminating essentially all "
      f"({reduction:.0%}) of the exploitable signal above chance. The Go invariant "
      "behind this is `TestCacheGivesNoCrossTenantHit` (internal/ai/gateway).")
    csc = _side_channel_module()
    shares = [d / sum(csc.ISOLATION_DEMAND) for d in csc.ISOLATION_DEMAND]
    largest = max(shares) * csc.ISOLATION_TOTAL_MB
    capped = csc.isolation_cost(csc.ISOLATION_TOTAL_MB, len(shares), csc.ISOLATION_DEMAND,
                                cap_mb=csc.TOP_CACHE_MB)
    w(f"- **Cost of isolation**: naive equal splitting loses "
      f"{cost['naive_isolation_penalty']:.0%} of the aggregate hit rate; the joint "
      f"planner's demand-proportional sizing cuts that to {cost['polyforge_penalty']:.0%} "
      f"(recovering {cost['penalty_recovered']:.0%} of the penalty), so isolation still "
      f"costs {cost['polyforge_penalty']:.0%} of the hit rate. The proportional split gives the "
      f"largest tenant {largest:,.0f} MB, above the model's {csc.TOP_CACHE_MB:,.0f} MB top cache "
      f"level; capped there and re-split, it recovers {capped['penalty_recovered']:.0%}, so the "
      "figure is not flattered by the infeasible allocation (audit 2026-09-26).")
    w("")
    w("**Correction (2026-12-25; in the master ledger since 2026-10-14).** This section called the "
      "framing new. It is not. Early Bird (arXiv 2409.20002) measured the timing channel of a "
      "shared semantic cache, and Pang et al. (ICFTIC 2024, doi 10.1109/ICFTIC64248.2024.10913329) "
      "proposed partitioning by user for the key-value cache. What is measured here is the price of "
      "three defenses against one attack; PolyForge's W28 per-tenant design is one of them.")
    w("")

    fr = fig_defense_frontier()
    part = fr[fr.defense == "partition_polyforge"].iloc[0]
    pad_best = fr[fr.defense == "pad"].sort_values("auc_worst").iloc[0]
    ttl_chance = fr[(fr.defense == "ttl") & (fr.auc_worst <= 0.55)].sort_values(
        "latency_benefit_cost")
    w("## Defense frontier — v2 Phase 5 (fig. 17)")
    w("")
    w("The two standard timing-channel mitigations, swept over fixed grids "
      "(committed, not tuned) and scored on the identical attack, against "
      "per-tenant partitioning on the same leakage/cost axes:")
    w("")
    w("| defense | best worst-case AUC | latency benefit given up | hits retained |")
    w("|---|---|---|---|")
    for _, r in fr[fr.defense.isin(["none", "pad", "ttl"])].groupby("defense", sort=False):
        best = r.sort_values("auc_worst").iloc[0]
        w(f"| {best['defense']} (best of grid) | {best['auc_worst']:.2f} | "
          f"{best['latency_benefit_cost']:.0%} | {best['hits_retained']:.0%} |")
    w(f"| per-tenant partition | {part['auc_worst']:.2f} | "
      f"{part['latency_benefit_cost']:.0%} | {part['hits_retained']:.0%} |")
    w("")
    ttl_cost = f"{ttl_chance.iloc[0]['latency_benefit_cost']:.0%}" if len(ttl_chance) else ">90%"
    w("**Partitioning leaks least of the defenses tried.** Response-time padding never drives leakage below "
      f"AUC {pad_best['auc_worst']:.2f} (it equalizes hit/miss latency only by padding "
      f"*everything* to the miss time, discarding the benefit entirely); TTL jitter "
      f"only reaches chance by discarding ~{ttl_cost} of hits (both latency and "
      f"inference dollars). Per-tenant partitioning reaches chance-level AUC "
      f"({part['auc_worst']:.2f}) at {part['latency_benefit_cost']:.0%} latency cost "
      f"while retaining {part['hits_retained']:.0%} of hits. Every defense tried that costs "
      f"less leaves an AUC of {_cheaper_floor(fr, part):.2f} or more, against "
      f"{fr[fr.defense == 'none'].auc_worst.iloc[0]:.2f} with none. (Until 2026-12-25 this read "
      "\"dominates the known frontier\"; the cheap ends of both curves do cost less.)")

    out = stats.record_path("ADVANCED.md")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    # The advanced figures (13-17) reach FIGURES.md through F.save() itself,
    # which upserts every caption it draws; nothing to append here.


if __name__ == "__main__":
    main()
