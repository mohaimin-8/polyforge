"""H11's live runs against each other and against the twins (programme 2).

  collect    of the downloaded artifacts, per schedule the first attempt that has seven measurements;
  table      one row per run: what it cost, and what both twins had expected of it;
  claims     on every schedule d = log J(a) - log J(b), so d is a ratio of costs and every schedule counts the same.
             A claim that a costs more than b is a one-sided paired t-test of d > 0. Equivalence is two one-sided
             tests against a margin. Holm's correction runs over all of them;
  twins      Spearman's rank correlation of the expected with the live J over all runs, and the typical size of the
             error (the median of |log(live / expected)|), with intervals from schedules drawn with replacement. Two
             tests, each of two parts that must both hold: the twin that holds every request reaches fixed targets,
             and it is better at both than the twin that forgets. Beside them what each twin's choice of an arm
             costs, the claims' contrasts in each twin, and what needs no simulator: the averages of the other live
             schedules.

    python h11_score.py collect --plan pilot_plan.json --from DOWNLOADS --out pilot/runs
    python h11_score.py score --plan pilot_plan.json --runs pilot/runs --expected pilot/expected.csv \
        --title "H11's pilot" --out pilot/PILOT.md
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
from pathlib import Path
from typing import Mapping, NamedTuple, Sequence

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parents[1] / "research" / "registration"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import seven_arms  # noqa: E402
from wp14_score import holm  # noqa: E402

ALPHA = 0.05
MARGIN = 0.10                        # a tenth of the cost: more than a pilot's noise, less than any effect below
RANK, ERROR = 0.8, 0.10              # what a twin has to reach: WP11's rank correlation; a tenth of J, as MARGIN
DRAWS, DRAW_SEED = 5000, 20261228
KEPT = "kept.json"                   # collect's word on what it left out
TWINS = {"J_twin": "holds every request", "J_forgets": "forgets"}
AVERAGES = {"J_averages": "none: the averages of the other live schedules"}


class Claim(NamedTuple):
    name: str
    costs_more: str
    than: str
    says: str


CLAIMS = (
    Claim("H11a", "apart", "joint", "two knobs that do not know of each other cost more than one decision about both"),
    Claim("H11b", "apart", "order", "moving the same two knobs one after the other saves part of that"),
    Claim("H11c", "order", "joint", "but not all of it"),
    Claim("H11d", "forgets", "joint", "a planner that does not see the waiting requests costs more"),
    Claim("H11e", "keda_vpa", "keda", "a second autoscaler that does not know of the first costs more than none"),
    Claim("H11f", "fixed", "joint", "here scaling pays: the best fixed plan costs more"))
EQUAL = (
    Claim("H11g", "keda", "joint", "one knob whose settings are all well chosen does as well as the joint planner"),
    Claim("H11h", "forgets", "joint", "what the sight of the waiting requests is worth to a planner here, if anything, "
          "is less than a tenth of the cost"))
TWIN_CLAIMS = {
    "H11i": "a simulator that holds every request ranks the runs and is right about their cost",
    "H11j": "a simulator has to hold them: the one that forgets is worse at both"}


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def fault(folder: Path) -> str | None:
    """Why the folder does not hold seven measurements."""
    for arm in seven_arms.ARMS:
        if not (folder / f"{arm}.json").exists():
            return f"no run of {arm}"
        if problems := read_json(folder / f"{arm}.json")["problems"]:
            return f"{arm}: {problems[0]}"
    return None


def squeeze(path: Path, content: bytes) -> None:
    """gzip without a time in it: the same content gives the same bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(content, mtime=0))


def collect(plan: Mapping, downloads: Path, out: Path) -> dict:
    said: dict = {"incomplete": {}, "missing": []}
    for s in plan["schedules"]:
        number, kept = str(s["number"]), False
        attempts = sorted(downloads.glob(f"runs-{number}-*"), key=lambda p: int(p.name.rsplit("-", 1)[1]))
        for attempt in attempts:
            if why := fault(attempt / number):
                said["incomplete"][f"{number} (attempt {attempt.name.rsplit('-', 1)[1]})"] = why
            elif not kept:
                kept = True
                for file in sorted((attempt / number).glob("*.json")):
                    squeeze(out / number / f"{file.name}.gz", file.read_bytes())
        if not kept:
            said["missing"].append(s["number"])
    out.mkdir(parents=True, exist_ok=True)
    (out / KEPT).write_text(json.dumps(said, indent=1) + "\n", encoding="utf-8", newline="\n")
    return said


def first_word(rec: Mapping) -> float | None:
    """Seconds from the load's start to the controller's first decision."""
    return rec["planner"]["decisions"][0]["t"] if rec["planner"] else rec["controllers_s"]


def table(plan: Mapping, runs: Path, expected: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for s in plan["schedules"]:
        for arm in seven_arms.ARMS:
            path = runs / str(s["number"]) / f"{arm}.json.gz"
            if not path.exists():
                continue
            rec = json.loads(gzip.decompress(path.read_bytes()))
            if rec["problems"]:
                raise SystemExit(f"{path} is kept as a measurement but is none: {rec['problems']}")
            rows.append({"number": s["number"], "arm": arm, "shape": s["shape"], "sigma": s["sigma"],
                         "place": s["order"].index(arm), **{k: rec[k] for k in ("J", "cost", "late", "requests")},
                         "attainment": 1.0 - rec["late"] / rec["requests"], "first_word_s": first_word(rec),
                         "dead": max(r[4] for r in rec["readings"]), "stolen": rec["stolen"]})
    said = expected.rename(columns={"J": "J_twin", "attainment": "attainment_twin"})
    keep = ["number", "arm", "J_twin", "J_sd", "J_forgets", "attainment_twin", "attainment_forgets"]
    return pd.DataFrame(rows).merge(said[keep], on=["number", "arm"], how="left", validate="one_to_one")


def log_ratio(of: pd.DataFrame, a: str, b: str, column: str = "J") -> pd.Series:
    wide = of.pivot(index="number", columns="arm", values=column)
    return np.log(wide[a] / wide[b]).dropna()


def contrast(of: pd.DataFrame, a: str, b: str, column: str = "J") -> dict:
    """The mean log ratio of a's cost to b's, its 95% interval, and p of the one-sided paired t-test."""
    d = log_ratio(of, a, b, column)
    n, mean, se = len(d), float(d.mean()), float(d.sem())
    low, high = stats.t.interval(0.95, n - 1, mean, se)
    return {"n": n, "mean": mean, "sd": float(d.std()), "low": float(low), "high": float(high),
            "p": float(stats.t.sf(mean / se, n - 1)), "worse": float((d > 0).mean()),
            "p_wilcoxon": float(stats.wilcoxon(d, alternative="greater").pvalue)}


def equivalence(of: pd.DataFrame, a: str, b: str, margin: float) -> dict:
    """Two one-sided tests that the ratio of the costs is within 1/(1 + margin) and 1 + margin."""
    d, edge = log_ratio(of, a, b), math.log1p(margin)
    n, mean, se = len(d), float(d.mean()), float(d.sem())
    low, high = stats.t.interval(0.90, n - 1, mean, se)
    sides = (stats.t.sf((mean + edge) / se, n - 1), stats.t.cdf((mean - edge) / se, n - 1))
    ranks = (stats.wilcoxon(d + edge, alternative="greater"), stats.wilcoxon(d - edge, alternative="less"))
    return {"n": n, "mean": mean, "sd": float(d.std()), "low90": float(low), "high90": float(high),
            "p": float(max(sides)), "p_wilcoxon": float(max(r.pvalue for r in ranks))}


def verdicts(of: pd.DataFrame) -> dict[str, dict]:
    found = {c.name: contrast(of, c.costs_more, c.than) for c in CLAIMS}
    found |= {c.name: equivalence(of, c.costs_more, c.than, MARGIN) for c in EQUAL}
    corrected = holm({name: f["p"] for name, f in found.items()}, list(found))
    return {name: {**f, "p_holm": corrected[name], "supported": corrected[name] < ALPHA} for name, f in found.items()}


def rank(a: Sequence[float], b: Sequence[float]) -> float:
    return float(stats.spearmanr(a, b).statistic)


def agreement(of: pd.DataFrame, twin: str) -> dict:
    error = np.log(of["J"] / of[twin])
    return {"spearman": rank(of[twin], of["J"]), "median_abs_log_error": float(error.abs().median()),
            "within": float(np.mean([rank(g[twin], g["J"]) for _, g in of.groupby("number")])),
            "mean_log_error": float(error.mean()),
            "by_arm": {arm: rank(g[twin], g["J"]) for arm, g in of.groupby("arm", sort=False)}}


def averages(of: pd.DataFrame) -> pd.Series:
    """What can be said of a run's J without a simulator: what its arm cost per request on the other live schedules of
    the same volatility, times the run's requests."""
    runs = of[["J", "requests"]]
    others = runs.groupby([of["arm"], of["sigma"]]).transform("sum") - runs
    return others["J"] / others["requests"] * runs["requests"]


def centred_ranks(of: np.ndarray) -> np.ndarray:
    ranks = stats.rankdata(of, axis=1)
    return ranks - ranks.mean(axis=1, keepdims=True)


def fit(live: np.ndarray, holds: np.ndarray, forgets: np.ndarray) -> np.ndarray:
    """Per draw of (draw, schedule, arm): rank correlation and typical error of the twin that holds every request, then
    both less those of the other."""
    live, holds, forgets = (x.reshape(len(x), -1) for x in (live, holds, forgets))
    a, ranks, errors = centred_ranks(live), [], []
    for twin in (holds, forgets):
        b = centred_ranks(twin)
        ranks.append((a * b).sum(axis=1) / np.sqrt((a * a).sum(axis=1) * (b * b).sum(axis=1)))
        errors.append(np.expm1(np.median(np.abs(np.log(live / twin)), axis=1)))
    return np.column_stack([ranks[0], errors[0], ranks[0] - ranks[1], errors[0] - errors[1]])


def twin_tests(live: np.ndarray, holds: np.ndarray, forgets: np.ndarray, draws: int = DRAWS,
               seed: int = DRAW_SEED) -> dict[str, dict]:
    """Both twins' tests on arrays of J, one row per schedule and one column per arm. A part holds when its whole 95%
    interval, from schedules drawn with replacement, lies on the right side."""
    n = len(live)
    pick = np.random.default_rng(seed).integers(n, size=(draws, n))
    at, drawn = fit(live[None], holds[None], forgets[None])[0], fit(live[pick], holds[pick], forgets[pick])
    rank, error, d_rank, d_error = ((float(x), *map(float, side)) for x, side in
                                    zip(at, np.quantile(drawn, (0.025, 0.975), axis=0).T))
    return {"H11i": {"rank": rank, "error": error, "supported": rank[1] >= RANK and error[2] <= ERROR},
            "H11j": {"rank": d_rank, "error": d_error, "supported": d_rank[1] > 0 and d_error[2] < 0}}


def wide(of: pd.DataFrame, column: str) -> np.ndarray:
    """One row per schedule and one column per arm."""
    return of.pivot(index="number", columns="arm", values=column)[list(seven_arms.ARMS)].to_numpy()


def by_schedule(of: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """J live, J of the twin that holds every request and of the one that forgets, as twin_tests takes them."""
    live, holds, forgets = (wide(of, c) for c in ("J", *TWINS))
    return live, holds, forgets


def advice(live: np.ndarray, twin: np.ndarray) -> float:
    """How much more than each schedule's best arm the arm costs that the twin holds for the best, on average."""
    return float(np.mean(live[np.arange(len(live)), twin.argmin(axis=1)] / live.min(axis=1)) - 1.0)


def percent(log: float) -> str:
    return f"{100 * math.expm1(log):+.1f}%"


def arm_rows(of: pd.DataFrame) -> list[str]:
    out = ["| arm | mean J (USD) | cost of the cores | late requests | attainment | J expected | J expected, forgets | "
           "first word (s) | dead pods, most |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for arm in seven_arms.ARMS:
        g = of[of["arm"] == arm]
        word = f"{g['first_word_s'].min():.0f} to {g['first_word_s'].max():.0f}" if g["first_word_s"].notna().all() \
            else "-"
        out.append(f"| {seven_arms.LABELS[arm]} | {g['J'].mean():.4f} | {g['cost'].mean():.4f} | "
                   f"{g['late'].mean():.0f} | {g['attainment'].mean():.3f} | {g['J_twin'].mean():.4f} | "
                   f"{g['J_forgets'].mean():.4f} | {word} | {g['dead'].max()} |")
    return out


def claim_rows(of: pd.DataFrame) -> list[str]:
    found = verdicts(of)
    out = ["| claim | live | 95% interval | sd of the log ratio | worse in | p (Holm) | supported | p of Wilcoxon's "
           "test, not corrected | expected | expected, forgets |", "|---|---:|---|---:|---:|---:|---|---:|---:|---:|"]
    for c in (*CLAIMS, *EQUAL):
        f = found[c.name]
        low, high = (f["low"], f["high"]) if "low" in f else (f["low90"], f["high90"])
        said = [percent(float(log_ratio(of, c.costs_more, c.than, twin).mean())) for twin in TWINS]
        more = f"{100 * f['worse']:.0f}% of schedules" if "worse" in f else "-"
        sign = "against" if "worse" in f else f"within {100 * MARGIN:.0f}% of"
        out.append(f"| **{c.name}** {seven_arms.LABELS[c.costs_more]} {sign} {seven_arms.LABELS[c.than]} | "
                   f"{percent(f['mean'])} | {percent(low)} to {percent(high)}{'' if 'low' in f else ' (90%)'} | "
                   f"{f['sd']:.3f} | {more} | {f['p_holm']:.2g} | {'yes' if f['supported'] else 'no'} | "
                   f"{f['p_wilcoxon']:.2g} | {said[0]} | {said[1]} |")
    return out


def group_rows(of: pd.DataFrame) -> list[str]:
    """Every claim's live ratio for the demands of one volatility, and for those of one shape."""
    claims = (*CLAIMS, *EQUAL[:1])                        # H11h's contrast is H11d's
    out = ["| demands | schedules | " + " | ".join(c.name for c in claims) + " |",
           "|---|" + "---:|" * (len(claims) + 1)]
    for by, name in (("sigma", "volatility {:g}"), ("shape", "{}")):
        for value, g in of.groupby(by, sort=False):
            ratios = [percent(float(log_ratio(g, c.costs_more, c.than).mean())) for c in claims]
            out.append(f"| {name.format(value)} | {g['number'].nunique()} | " + " | ".join(ratios) + " |")
    return out


def twin_test_rows(of: pd.DataFrame, draws: int) -> list[str]:
    found = twin_tests(*by_schedule(of), draws)
    what = {"H11i": f"holds every request; targets: at least {RANK:g}, at most {100 * ERROR:.0f}%",
            "H11j": "holds every request, less the one that forgets"}
    out = ["| claim | rank correlation | typical error | supported |", "|---|---:|---:|---|"]
    for name, sign, unit in (("H11i", "", "%"), ("H11j", "+", " points")):
        (r, r_low, r_high), (e, e_low, e_high) = found[name]["rank"], (100 * x for x in found[name]["error"])
        out.append(f"| **{name}** {what[name]} | {r:{sign}.3f} ({r_low:{sign}.3f} to {r_high:{sign}.3f}) | "
                   f"{e:{sign}.1f}{unit} ({e_low:{sign}.1f} to {e_high:{sign}.1f}) | "
                   f"{'yes' if found[name]['supported'] else 'no'} |")
    return out


def twin_rows(of: pd.DataFrame, draws: int) -> list[str]:
    out = [*twin_test_rows(of, draws), "", "Intervals: 95%, schedules drawn with replacement. A claim is supported "
           "when both of its intervals lie on the right side.", "",
           "| twin | Spearman of J, all runs | of the arms within a schedule, mean | typical error of J | mean error "
           "of J | its choice of an arm costs | Spearman per arm |", "|---|---:|---:|---:|---:|---:|---|"]
    of = of.assign(J_averages=averages(of))
    for twin, name in {**TWINS, **AVERAGES}.items():
        a = agreement(of, twin)
        each = ", ".join(f"{seven_arms.LABELS[arm]} {r:+.2f}" for arm, r in a["by_arm"].items())
        out.append(f"| {name} | {a['spearman']:+.3f} | {a['within']:+.3f} | {percent(a['median_abs_log_error'])} | "
                   f"{percent(a['mean_log_error'])} | {100 * advice(wide(of, 'J'), wide(of, twin)):+.1f}% | {each} |")
    return [*out, "", "The last row needs no simulator: what the arm cost per request on the other live schedules of "
            "the same volatility, times the run's requests."]


def report(plan: Mapping, of: pd.DataFrame, kept: Mapping, title: str, draws: int = DRAWS) -> str:
    complete = of.groupby("number")["arm"].size().eq(len(seven_arms.ARMS)).sum()
    lost = "; ".join(f"{k}: {v}" for k, v in kept["incomplete"].items()) or "none"
    settings = [f"| {s} | " + " | ".join(" ".join(f"{x:g}" for x in arms[arm]) for arm in seven_arms.ARMS) + " |"
                for s, arms in plan["settings"].items()]
    return "\n".join([
        f"# {title}", "", f"Generated by `testbed/h11/h11_score.py`. {complete} of {len(plan['schedules'])} schedules, "
        f"each with its seven arms on one machine, {plan['seconds'] / 60:.0f} minutes per run. J = the cost of the "
        f"cores + {plan['kappa']:g} USD per late request. Ratios are geometric means over the schedules. Attempts "
        f"without seven measurements: {lost}.", "", "## The arms", "", *arm_rows(of), "", "## The claims", "",
        *(f"- **{c.name}**: {c.says}." for c in (*CLAIMS, *EQUAL)), "", *claim_rows(of), "",
        "The same live ratios for parts of the demands, without a test:", "", *group_rows(of), "",
        "## The twins", "", *(f"- **{name}**: {says}." for name, says in TWIN_CLAIMS.items()), "",
        *twin_rows(of, draws), "", "## The settings", "",
        "Per volatility of the demand: a planner's headroom; KEDA's cores per pod, target and window; the fixed plan's "
        "pods and cores.", "", "| volatility | " + " | ".join(seven_arms.LABELS.values()) + " |",
        "|---:" * (len(seven_arms.ARMS) + 1) + "|", *settings, ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    one = sub.add_parser("collect")
    one.add_argument("--from", dest="downloads", type=Path, required=True)
    two = sub.add_parser("score")
    for name in ("runs", "expected"):
        two.add_argument(f"--{name}", type=Path, required=True)
    two.add_argument("--title", required=True)
    for each in (one, two):
        each.add_argument("--plan", type=Path, required=True)
        each.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    plan = read_json(args.plan)
    if args.cmd == "collect":
        print(json.dumps(collect(plan, args.downloads, args.out), indent=1))
        return 0
    text = report(plan, table(plan, args.runs, pd.read_csv(args.expected)), read_json(args.runs / KEPT), args.title)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
