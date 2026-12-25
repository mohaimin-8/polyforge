"""Section 20 of EXPLORATORY_RERUNS.md: what programme 2's tuned controllers had to do.

How often the controllers of WP9's six campaigns moved a knob, what the interaction index says of
the joint planner's decisions there, and the same comparison where the knobs have work. Built from
the runs of exploratory_knobs.py. It is a section, not a record: analysis_exploratory_reruns.py
writes the file.

EXPLORATORY: no verdict.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import exploratory_knobs as reruns  # noqa: E402

protocol, tune = reruns.protocol, reruns.tune
SCORES = ("J", "cost_term", "violation_term", "unfairness_term", "quality_term")
KEYS = ["condition", "arm", "workload"]
LABEL = {"joint": "joint", "per_knob": "per-knob", "one_knob": "one knob at a time",
         "layers": "independent layers", "rules": "rules"}
NARROW = tuple(c.name for c in reruns.WITH_WORK if c.width == 2)
WIDE = next(c.name for c in reruns.WITH_WORK if c.width != 2)
BY_LOAD = tuple(sorted((reruns.CONDITIONS["B own"], reruns.CONDITIONS["B load"], *reruns.SWEEP), key=lambda c: c.load))
EXPECTED_BELOW = 2.0                      # % of J: the expectation in exploratory_knobs.py's docstring
RESPONSE_TOKENS = 48                      # what the campaigns' plant B counts a request as
CAUSES = ("would_serve", "after_missed", "at_one")
CURVE = reruns.RESEARCH / "speccurve" / "full" / "curve_effects.csv.gz"


def load_runs() -> pd.DataFrame:
    return pd.read_csv(reruns.CSV, float_precision="round_trip")


def held_out(runs: pd.DataFrame, conditions: tuple[reruns.Condition, ...]) -> pd.DataFrame:
    """The held-out runs of these conditions, all of them there, the arms in the paper's order."""
    order = {c.name: i for i, c in enumerate(conditions)}
    rows = runs[(runs.phase == "evaluation") & runs.condition.isin(order)]
    for (name, arm), of in rows.groupby(["condition", "arm"]):
        if sorted(of.workload) != sorted(protocol.pick_workloads("evaluation")):
            raise ValueError(f"{name}, {arm}: not one run per held-out workload")
    places = {**order, **{arm: i for i, arm in enumerate(LABEL)}}
    return rows.sort_values(["condition", "arm", "workload"], ignore_index=True,
                            key=lambda column: column if column.name == "workload" else column.map(places))


def recorded() -> pd.DataFrame:
    """The same runs as the campaigns recorded them."""
    frames = []
    for condition in reruns.CAMPAIGNS:
        runs = pd.read_csv(reruns.FULL / condition.folder / "runs.csv.gz", low_memory=False,
                           float_precision="round_trip")
        overall = (runs.phase == "evaluation") & runs.granularities.astype(str).str.contains("overall")
        frames.append(runs[overall].assign(condition=condition.name))
    return pd.concat(frames, ignore_index=True)


def gate(campaigns: pd.DataFrame, before: pd.DataFrame) -> tuple[int, float]:
    """(scores compared, largest difference): counting a run's settings must not change it."""
    pairs = campaigns.merge(before, on=[*KEYS, "config"], suffixes=("", "_before"), validate="1:1")
    if not len(pairs) == len(campaigns) == len(before):
        raise ValueError(f"{len(campaigns)} runs, {len(before)} recorded, {len(pairs)} in both")
    apart = [float((pairs[s] - pairs[f"{s}_before"]).abs().max()) for s in SCORES]
    return len(pairs) * len(SCORES), max(apart)


def knob_use(rows: pd.DataFrame) -> pd.DataFrame:
    """Per condition and arm: where the knobs stood, in % of tenant-steps, how often one moved, in %
    of the intervals after a tenant's first, and the % of runs in which none ever did."""
    moves = [f"moved_{k}" for k in reruns.KNOBS]
    still = rows.assign(still=rows[moves].sum(axis=1) == 0)
    sums = still.groupby(["condition", "arm"], sort=False).sum(numeric_only=True)
    steps, intervals = sums.tenant_steps, sums.intervals
    return pd.DataFrame({
        "one_replica": 100 * sums.one_replica / steps, "replicas": sums.replicas / steps,
        "start_cache": 100 * sums.start_cache / steps, "small": 100 * sums.tier_small / steps,
        "better": 100 * (sums.tier_mid + sums.tier_large) / steps, "refused": 100 * sums.tier_none / steps,
        **{m: 100 * sums[m] / intervals for m in [*moves, "moved_two"]},
        "still": 100 * sums.still / still.groupby(["condition", "arm"], sort=False).size()})


def index_use(rows: pd.DataFrame) -> pd.DataFrame:
    """Per condition, over the joint planner's decisions: what the interaction index says of them."""
    sums = rows[rows.arm == "joint"].groupby("condition", sort=False).sum(numeric_only=True)
    return pd.DataFrame({
        "decisions": sums.decisions, "inside": sums.inside, "violations": sums.violations,
        "index": 100 * sums.index_sum / sums.phi_sum, "loss": 100 * sums.loss_sum / sums.phi_sum,
        "costly": 100 * sums.costly / sums.inside})


def gains(rows: pd.DataFrame) -> pd.DataFrame:
    """Per condition and other arm: J(arm) minus J(joint) over the held-out workloads, as WP9 has it."""
    out = []
    for name, of in rows.groupby("condition", sort=False):
        scores = {arm: at.set_index("workload").sort_index() for arm, at in of.groupby("arm", sort=False)}
        joint = scores.pop("joint")
        for arm in (a for a in LABEL if a in scores):
            by = scores[arm][list(SCORES)] - joint[list(SCORES)]
            low, high = protocol.bootstrap_ci(by.J.to_numpy())
            out.append({"condition": name, "arm": arm, "joint": joint.J.mean(), "gain": by.J.mean(),
                        "low": low, "high": high, "percent": 100 * by.J.mean() / joint.J.mean(),
                        "better": int((by.J > 0).sum()), "worse": int((by.J < 0).sum()),
                        **{s: by[s].mean() for s in SCORES[1:]}})
    return pd.DataFrame(out)


def by_refusals(rows: pd.DataFrame) -> pd.DataFrame:
    """The gains of joint over per-knob and one-knob search, apart for the workloads in which the other
    arm refused tenants for longer than joint search did, and for the rest."""
    keyed = rows.set_index(["condition", "arm", "workload"]).sort_index()
    out = []
    for name in dict.fromkeys(rows.condition):
        for arm in (a for a in ("per_knob", "one_knob") if a in set(rows[rows.condition == name].arm)):
            other, joint = keyed.loc[(name, arm)], keyed.loc[(name, "joint")]
            gain, longer = other.J - joint.J, other.tier_none > joint.tier_none
            out.append({"condition": name, "arm": arm,
                        "longer": int(longer.sum()), "gain_longer": gain[longer].mean(),
                        "others": int((~longer).sum()), "gain_others": gain[~longer].mean()})
    return pd.DataFrame(out)


def gain_where_longer(split: pd.DataFrame, arm: str) -> tuple[int, float]:
    """Over the loads of the sweep: in how many workloads this arm refused tenants for longer than joint
    search, and how much of joint search's whole gain over it lies there, in %."""
    of = split[(split.arm == arm) & split.condition.isin([c.name for c in BY_LOAD])]
    there = (of.longer * of.gain_longer.fillna(0)).sum()
    return int(of.longer.sum()), 100 * there / (there + (of.others * of.gain_others.fillna(0)).sum())


def budgets(runs: pd.DataFrame) -> pd.DataFrame:
    """The settings run at both tuning budgets: each arm's mean J at either, and joint search's gain over
    it in % of J(joint), with WP9's interval at the whole budget."""
    out = []
    for whole in reruns.WHOLE_BUDGET:
        small = next(c for c in reruns.WITH_WORK if whole.name.startswith(f"{c.name}, "))
        scores, by = [], []
        for condition in (small, whole):
            rows = held_out(runs, (condition,))
            scores.append(rows.groupby("arm").J.mean())
            by.append(gains(rows).set_index("arm"))
        for arm in (a for a in LABEL if a in scores[1]):
            row = {"condition": small.name, "arm": arm, "J_small": scores[0][arm], "J_whole": scores[1][arm]}
            if arm != "joint":
                g = by[1].loc[arm]
                row |= {"small": by[0].percent[arm], "whole": g.percent,
                        "whole_low": 100 * g.low / g.joint, "whole_high": 100 * g.high / g.joint}
            out.append(row)
    return pd.DataFrame(out)


def sweep(runs: pd.DataFrame, one: dict[str, float]) -> pd.DataFrame:
    """Plant B's synthetic mix from the campaign's load upwards: joint search's gain over per-knob and
    one-knob search in % of J(joint) with its interval, joint search's replicas, and what each refused."""
    rows = held_out(runs[runs.arm.isin(reruns.SEARCHES)], BY_LOAD)
    by, out = gains(rows).set_index(["condition", "arm"]), []
    steps = rows.groupby(["condition", "arm"])[["tier_none", "replicas", "tenant_steps"]].sum()
    for c in BY_LOAD:
        row = {"load": c.load, "demand": c.load * one["median"] / 100, "joint": by.loc[(c.name, "per_knob"), "joint"],
               "replicas": steps.replicas[c.name, "joint"] / steps.tenant_steps[c.name, "joint"]}
        for arm in reruns.SEARCHES:
            row[f"refused_{arm}"] = 100 * steps.tier_none[c.name, arm] / steps.tenant_steps[c.name, arm]
        for arm in reruns.SEARCHES[1:]:
            g = by.loc[(c.name, arm)]
            row |= {arm: g.percent, f"{arm}_low": 100 * g.low / g.joint, f"{arm}_high": 100 * g.high / g.joint}
        out.append(row)
    return pd.DataFrame(out)


def refusals_by_cause(runs: pd.DataFrame) -> pd.DataFrame:
    """Per setting and planner: the decisions that refuse a tenant's requests, those among them that a joint
    search would have served from the same state, those at or after such a missed chance, and those that leave
    one replica."""
    looks = runs[runs.phase == "refusals"]
    before = runs[runs.phase == "evaluation"]
    pairs = looks.merge(before[[*KEYS, "config", "J"]], on=[*KEYS, "config"], suffixes=("", "_before"), validate="1:1")
    if len(pairs) != len(looks) or (pairs.J != pairs.J_before).any():
        raise ValueError("a run whose refusals were looked at has another score than before")
    order = {arm: i for i, arm in enumerate(LABEL)} | {name: i for i, name in enumerate(reruns.CONDITIONS)}
    sums = looks.groupby(["condition", "arm"], as_index=False)[["refusing", *CAUSES]].sum()
    return sums.sort_values(["condition", "arm"], key=lambda c: c.map(order), ignore_index=True)


def headroom(runs: pd.DataFrame) -> pd.DataFrame:
    """Per setting that has WP1's clairvoyant lines: mean J of the best fixed plan and of LB2, what lies
    between the two in % of the former, and joint control's J."""
    made = runs[runs.phase == "reference"].pivot(index=["condition", "workload"], columns="arm", values="J")
    lines = [pd.read_csv(reruns.FULL / c.folder / "references.csv.gz").assign(condition=c.name)
             for c in reruns.CAMPAIGNS]
    every = pd.concat([*lines, made.reset_index()], ignore_index=True)
    for name, of in every.groupby("condition"):
        if sorted(of.workload) != sorted(protocol.pick_workloads("evaluation")):
            raise ValueError(f"{name}: not one reference per held-out workload")
    means = every.groupby("condition", sort=False)[["static", "lb2"]].mean()
    joint = runs[(runs.phase == "evaluation") & (runs.arm == "joint")].groupby("condition").J.mean()
    return means.assign(percent=100 * (means.static - means.lb2) / means.static, joint=joint)


def load_of_one_replica() -> dict[str, float]:
    """What the held-out tenants' mean demand asks of one replica on the small tier, in % of what it
    serves, and the % of tenants who ask for more than one if a request has its window's length."""
    population = json.loads(protocol.POPULATION.read_text(encoding="utf-8"))
    names = set(protocol.pick_workloads("evaluation"))
    tenants = pd.DataFrame([t for w in population["workloads"] if w["workload"] in names for t in w["tenants"]])
    share = 100 * tenants.rate_rps / tune.plant_bundle("B")[0]["replica_capacity_wu"]
    length = tenants.resp_tokens / RESPONSE_TOKENS
    return {"median": share.median(), "p90": float(np.percentile(share, 90)), "max": share.max(),
            "tokens": float(np.average(tenants.resp_tokens, weights=tenants.rate_rps)),
            "more_than_one": 100 * float((share * length > 100).mean())}


def curve_by_comparator(curve: pd.DataFrame) -> pd.DataFrame:
    """The specification curve (WP5) one comparator at a time: the % of specifications in which joint
    control is significantly better and worse, over all of them and where both arms have one budget mode."""
    marked = curve.assign(better=100.0 * (curve.lo > 0), worse=100.0 * (curve.hi < 0))
    alike = marked[marked.joint_budget == marked.comparator_budget]
    rows = {arm: {"specifications": len(of), "better": of.better.mean(), "worse": of.worse.mean(),
                  "median": of.effect.median(), "alike_better": alike[alike.comparator == arm].better.mean(),
                  "alike_worse": alike[alike.comparator == arm].worse.mean()}
            for arm, of in marked.groupby("comparator")}
    return pd.DataFrame.from_dict(rows, orient="index").loc[[a for a in LABEL if a in rows]]


# --- Tables -----------------------------------------------------------------

def use_table(use: pd.DataFrame) -> list[str]:
    L = ["| campaign | arm | one replica | small tier | cache where it started | replicas move | cache moves | "
         "tier moves | two knobs move | runs in which nothing moves |", "|---|---|" + "---:|" * 8]
    L += [f"| {name} | {LABEL[arm]} | {r.one_replica:.1f}% | {r.small:.1f}% | {r.start_cache:.1f}% | "
          f"{r.moved_replicas:.2f}% | {r.moved_cache_mb:.2f}% | {r.moved_tier:.2f}% | {r.moved_two:.2f}% | "
          f"{r.still:.0f}% |" for (name, arm), r in use.iterrows()]
    return [*L, ""]


def index_table(index: pd.DataFrame) -> list[str]:
    L = ["| setting | decisions | inside Theorem 1 | violations | index | one-step loss | decisions that lose |",
         "|---|---:|---:|---:|---:|---:|---:|"]
    L += [f"| {name} | {r.decisions:,.0f} | {100 * r.inside / r.decisions:.1f}% | {r.violations:.0f} | "
          f"{r['index']:.2f}% | {r.loss:.3f}% | {r.costly:.2f}% |" for name, r in index.iterrows()]
    return [*L, ""]


def gain_table(by: pd.DataFrame) -> list[str]:
    L = ["| setting | arm | J(joint) | J(arm) − J(joint) | 95% CI | % of J(joint) | workloads: joint better / "
         "worse | cost | violations | unfairness | lost quality |", "|---|---|---:|---:|---|---:|---:|" + "---:|" * 4]
    L += [f"| {r.condition} | {LABEL[r.arm]} | {r.joint:.4f} | {r.gain:+.4f} | [{r.low:+.4f}, {r.high:+.4f}] | "
          f"{r.percent:+.1f}% | {r.better} / {r.worse} | {r.cost_term:+.4f} | {r.violation_term:+.4f} | "
          f"{r.unfairness_term:+.4f} | {r.quality_term:+.4f} |" for r in by.itertuples()]
    return [*L, ""]


def refusal_table(by: pd.DataFrame) -> list[str]:
    L = ["| setting | arm | workloads it refused for longer | J(arm) − J(joint) there | other workloads | "
         "J(arm) − J(joint) there |", "|---|---|---:|---:|---:|---:|"]
    L += [f"| {r.condition} | {LABEL[r.arm]} | {r.longer} | "
          f"{f'{r.gain_longer:+.4f}' if r.longer else '—'} | {r.others} | "
          f"{f'{r.gain_others:+.4f}' if r.others else '—'} |" for r in by.itertuples()]
    return [*L, ""]


def curve_table(by: pd.DataFrame) -> list[str]:
    L = ["| joint control against | specifications | better | worse | median effect | better, one budget mode | "
         "worse, one budget mode |", "|---|" + "---:|" * 6]
    L += [f"| {LABEL[arm]} | {r.specifications:.0f} | {r.better:.0f}% | {r.worse:.0f}% | {r['median']:+.4f} | "
          f"{r.alike_better:.0f}% | {r.alike_worse:.0f}% |" for arm, r in by.iterrows()]
    return [*L, ""]


def work_table(use: pd.DataFrame) -> list[str]:
    L = ["| setting | arm | replicas | mid or large tier | refused | replicas move | cache moves | tier moves | "
         "two knobs move |", "|---|---|" + "---:|" * 7]
    L += [f"| {name} | {LABEL[arm]} | {r.replicas:.2f} | {r.better:.1f}% | {r.refused:.1f}% | "
          f"{r.moved_replicas:.1f}% | {r.moved_cache_mb:.1f}% | {r.moved_tier:.1f}% | {r.moved_two:.1f}% |"
          for (name, arm), r in use.iterrows()]
    return [*L, ""]


def sweep_table(by: pd.DataFrame) -> list[str]:
    L = ["| load | median tenant's mean demand, replicas | J(joint) | joint's replicas per tenant | gain over "
         "per-knob, % of J(joint) | gain over one knob at a time | refused: joint | per-knob | one knob at a time |",
         "|---:|---:|---:|---:|---|---|---:|---:|---:|"]
    L += [f"| {r.load:g} | {r.demand:.2f} | {r.joint:.4f} | {r.replicas:.2f} | "
          f"{r.per_knob:+.1f}% [{r.per_knob_low:+.1f}, {r.per_knob_high:+.1f}] | "
          f"{r.one_knob:+.1f}% [{r.one_knob_low:+.1f}, {r.one_knob_high:+.1f}] | {r.refused_joint:.1f}% | "
          f"{r.refused_per_knob:.1f}% | {r.refused_one_knob:.1f}% |" for r in by.itertuples()]
    return [*L, ""]


def budget_table(by: pd.DataFrame) -> list[str]:
    small, whole = (f"{c.configs} on {c.tuning}" for c in (reruns.WITH_WORK[0], reruns.WHOLE_BUDGET[0]))
    L = [f"| setting | arm | J, tuned with {small} | J, tuned with {whole} | gain of joint, {small} | gain of joint, "
         f"{whole} |", "|---|---|---:|---:|---:|---|"]
    for r in by.itertuples():
        gain = ("— | —" if r.arm == "joint" else
                f"{r.small:+.1f}% | {r.whole:+.1f}% [{r.whole_low:+.1f}, {r.whole_high:+.1f}]")
        L.append(f"| {r.condition} | {LABEL[r.arm]} | {r.J_small:.4f} | {r.J_whole:.4f} | {gain} |")
    return [*L, ""]


def cause_table(by: pd.DataFrame) -> list[str]:
    L = ["| setting | planner | decisions that refuse | a joint search from there would serve | at or after such a "
         "missed chance | leave one replica |", "|---|---|" + "---:|" * 4]
    for _, r in by.iterrows():
        shares = (f"{100 * r[cause] / r.refusing:.1f}%" if r.refusing else "—" for cause in CAUSES)
        L.append(f"| {r.condition} | {LABEL[r.arm]} | {r.refusing:,.0f} | {' | '.join(shares)} |")
    return [*L, ""]


def headroom_table(by: pd.DataFrame) -> list[str]:
    L = ["| setting | best fixed plan | LB2 | LB2 below the fixed plan | J(joint) |", "|---|---:|---:|---:|---:|"]
    L += [f"| {name} | {r.static:.4f} | {r.lb2:.4f} | {r.percent:.1f}% | {r.joint:.4f} |"
          for name, r in by.iterrows()]
    return [*L, ""]


def outcome(by: pd.DataFrame) -> str:
    """What became of the expectation written down before the runs with work."""
    gain = by[by.arm == "per_knob"].set_index("condition").percent
    above = [f"{name} {gain[name]:+.1f}%" for name in NARROW if gain[name] >= EXPECTED_BELOW]
    first = (f"at two-replica steps the gain stays below {EXPECTED_BELOW:g}% in all {len(NARROW)} settings" if not above
             else f"at two-replica steps the gain is not below {EXPECTED_BELOW:g}% everywhere ({', '.join(above)})")
    both = WIDE.removesuffix(", wide")
    more = "larger" if gain[WIDE] > gain[both] else "not larger"
    held = "held" if not above and more == "larger" else "did not hold" if above and more != "larger" else "half held"
    return (f"The expectation written in `exploratory_knobs.py` before these runs {held}: {first}, and with load and "
            f"quality both on it is {more} at eight-replica steps ({gain[WIDE]:+.1f}% against {gain[both]:+.1f}%).")


def campaign_part(runs: pd.DataFrame, one: dict[str, float]) -> list[str]:
    """What the controllers did in WP9's campaigns, and what there was to win."""
    rows = held_out(runs, reruns.CAMPAIGNS)
    compared, apart = gate(rows, recorded())
    lines = headroom(runs).loc[[c.name for c in reruns.CAMPAIGNS]]
    return ["WP9 (`research/comparators/`) compared five tuned controllers on 120 held-out workloads in six campaigns, "
            "and kept each run's scores, not its settings. `exploratory_knobs.py` ran the "
            f"{len(rows):,} held-out runs again and counted the settings.", "",
            f"**Validity gate: {'HOLDS' if apart < 1e-12 else 'FAILS'}.** {compared:,} scores against the campaigns' "
            f"own, largest difference {apart:.1e}.", "",
            "Where the knobs stood, in % of tenant-steps, and how often one moved, in % of the intervals after a "
            "tenant's first:", "", *use_table(knob_use(rows)),
            "One replica on the small tier is enough: at the held-out tenants' mean rates their demand fills "
            f"{one['median']:.0f}% of it at the median, {one['p90']:.0f}% at the 90th percentile and {one['max']:.0f}% "
            f"at most. Plant B counts a request as {RESPONSE_TOKENS} tokens; the windows' own responses have "
            f"{one['tokens']:.0f} on average, and with their lengths {one['more_than_one']:.0f}% of the tenants would "
            "ask for a second replica. In plant A chat never loads the replicas, and nothing in the campaigns' J "
            "prices the quality of an answer, so no arm has a reason to leave the small tier.", "",
            "Nor was there much to win. LB2 is WP1's lower bound for every controller inside the planners' move limits "
            f"and the cluster caps; it lies {lines.percent.min():.1f}% to {lines.percent.max():.1f}% below the best "
            "fixed plan, chosen with hindsight for each tenant:", "", *headroom_table(lines),
            "What the interaction index says of the joint planner's decisions, index and loss in % of the objective:",
            "", *index_table(index_use(rows))]


def work_part(runs: pd.DataFrame, one: dict[str, float]) -> list[str]:
    """The same comparison where the knobs have work, against what was expected of it."""
    rows = held_out(runs, reruns.WITH_WORK)
    by = gains(rows)
    return ["### Where the knobs have work", "",
            f"The five arms again, where a request takes {reruns.LOAD:g} times the work (`load`), which is the same as "
            f"{reruns.LOAD:g} times the requests and puts the median tenant's mean demand at "
            f"{reruns.LOAD * one['median'] / 100:.1f} replicas; or where J and the planners charge {reruns.QUALITY:g} "
            "for each unit of answer quality lost against the large tier (`quality`); or both. The tiers' unloaded "
            "latencies stay, and budgets are set from the heavier demand by the campaigns' rule. Every arm is tuned "
            f"anew in every setting ({reruns.CONFIGS} configurations, {reruns.TUNING_WORKLOADS} tuning workloads), "
            "then runs on the 120 held-out workloads. `wide`: the two planners may move eight replicas and to any "
            "cache size in one step. Positive: joint control is better.", "", *gain_table(by),
            outcome(by), "", "What the arms did with their knobs there:", "", *work_table(knob_use(rows)),
            "And what the index says of the joint planner's decisions:", "", *index_table(index_use(rows))]


def budget_part(runs: pd.DataFrame) -> list[str]:
    """Whether the arms that lost had been tuned too little."""
    small, whole = reruns.WITH_WORK[0], reruns.WHOLE_BUDGET[0]
    return ["### The whole tuning budget", "",
            f"{small.configs} configurations on {small.tuning} workloads is less tuning than the campaigns gave their "
            f"arms. The two settings with load ran once more with the campaigns' own budget, {whole.configs} "
            f"configurations on all {whole.tuning} tuning workloads, to see whether the arms that lost had been tuned "
            "too little:", "", *budget_table(budgets(runs)), "What the arms did with their knobs there:", "",
            *work_table(knob_use(held_out(runs, reruns.WHOLE_BUDGET)))]


def refusal_part(runs: pd.DataFrame) -> list[str]:
    """Where the gain of joint search sits: the workloads that the other search refused for longer, and why."""
    split = by_refusals(held_out(runs, (*reruns.WITH_WORK, *reruns.WHOLE_BUDGET, *reruns.SWEEP)))
    longer, share = gain_where_longer(split, "per_knob")
    loads = [c for c in BY_LOAD if c.name in set(split.condition)]
    return ["### Refusals", "",
            "The gain of joint search, apart for the workloads in which the other search refused tenants for longer "
            "than joint search did, and for the rest:", "", *refusal_table(split),
            f"Over the {len(loads)} loads from {loads[0].load:g} to {loads[-1].load:g}, per-knob search refused "
            f"tenants for longer in {longer} of the {120 * len(loads)} workloads, and {share:.0f}% of joint search's "
            "gain over it lies in them.", "",
            "A tenant is refused for as long as its tier is `none`. For every decision that leaves it there, "
            "`--refusals` asks what a joint search would have done from the same state, with the planner's own "
            "weights, step and forecast. Where it would have served, searching the knobs apart is what keeps the "
            "tenant out: the tier alone would serve badly on the replicas there are, and more replicas alone would "
            "cost and serve nobody. A chance missed once lasts. A refused tenant's replicas idle, so the planner "
            "takes them away, and from one replica a step of two often does not reach replicas enough even for a "
            "joint search. So the table also counts the refusing decisions at or after the first missed chance since "
            "the tenant was last served, and those that leave it one replica. What a refused request leaves on the "
            "replicas, on which sections 14 to 19 turn, does not matter in plant B: a tenant's replicas serve its AI "
            "requests and nothing else, so while those are refused nobody feels the load.", "",
            *cause_table(refusals_by_cause(runs))]


def sweep_part(runs: pd.DataFrame, one: dict[str, float]) -> list[str]:
    """The three searches from the campaign's load upwards, and what there is to win on the way."""
    return ["### From one replica upwards", "",
            "Plant B's synthetic mix again, from the campaign's load (1) to twice the setting above, each search tuned "
            "anew at each load. Gains in % of J(joint) with 95% intervals; refused in % of tenant-steps.", "",
            *sweep_table(sweep(runs, one)), "What there is to win there:", "",
            *headroom_table(headroom(runs).loc[[c.name for c in BY_LOAD]]),
            "And what the index says of the joint planner's decisions on the way:", "",
            *index_table(index_use(held_out(runs, BY_LOAD)))]


def curve_part() -> list[str]:
    curve = pd.read_csv(CURVE)
    return ["### The specification curve, one comparator at a time", "",
            "`research/speccurve/FULL_SPEC_CURVE.md` pools the four comparators. Joint control significantly better or "
            "worse, in % of the specifications, over all of them and over those in which both arms have the same "
            f"budget mode. {100 * (curve.quality_price > 0).mean():.0f}% of them price answer quality, which no "
            "planner's configuration in the campaigns could act on; the rules' tier is a parameter, so tuning could.",
            "", *curve_table(curve_by_comparator(curve))]


def section(runs: pd.DataFrame) -> list[str]:
    one, (seed, draws) = load_of_one_replica(), protocol.bootstrap_ci.__defaults__
    return ["## 20. What programme 2's tuned controllers had to do", "",
            f"Intervals in this section are WP9's: 95% bootstrap over the 120 workloads, {draws:,} resamples, "
            f"seed {seed}.", "", *campaign_part(runs, one), *work_part(runs, one), *budget_part(runs),
            *sweep_part(runs, one), *refusal_part(runs), *curve_part()]
