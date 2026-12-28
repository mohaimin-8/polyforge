"""H11's live runs against each other and against the twins (programme 2).

  collect    of the downloaded artifacts, per schedule the first attempt that has seven measurements;
  table      one row per run: what it cost, and what both twins had expected of it;
  claims     on every schedule d = log J(a) - log J(b), so d is a ratio of costs and every schedule counts the same.
             A claim that a costs more than b is a one-sided paired t-test of d > 0. Equivalence is two one-sided
             tests against a margin. Holm's correction runs over all of them;
  twins      Spearman's rank correlation of the expected with the live J over all runs, the typical size of the error,
             and the same contrasts in each twin beside the live ones.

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
KEPT = "kept.json"                   # collect's word on what it left out
TWINS = {"J_twin": "holds every request", "J_forgets": "forgets"}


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
SAME = Claim("H11g", "keda", "joint", "one knob whose settings are all well chosen does as well as the joint planner")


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
            "p": float(stats.t.sf(mean / se, n - 1)), "worse": float((d > 0).mean())}


def equivalence(of: pd.DataFrame, a: str, b: str, margin: float) -> dict:
    """Two one-sided tests that the ratio of the costs is within 1/(1 + margin) and 1 + margin."""
    d, edge = log_ratio(of, a, b), math.log1p(margin)
    n, mean, se = len(d), float(d.mean()), float(d.sem())
    low, high = stats.t.interval(0.90, n - 1, mean, se)
    sides = (stats.t.sf((mean + edge) / se, n - 1), stats.t.cdf((mean - edge) / se, n - 1))
    return {"n": n, "mean": mean, "sd": float(d.std()), "low90": float(low), "high90": float(high),
            "p": float(max(sides))}


def verdicts(of: pd.DataFrame) -> dict[str, dict]:
    found = {c.name: contrast(of, c.costs_more, c.than) for c in CLAIMS}
    found[SAME.name] = equivalence(of, SAME.costs_more, SAME.than, MARGIN)
    corrected = holm({name: f["p"] for name, f in found.items()}, list(found))
    return {name: {**f, "p_holm": corrected[name], "supported": corrected[name] < ALPHA} for name, f in found.items()}


def rank(a: Sequence[float], b: Sequence[float]) -> float:
    return float(stats.spearmanr(a, b).statistic)


def agreement(of: pd.DataFrame, twin: str) -> dict:
    error = np.log(of["J"] / of[twin])
    return {"spearman": rank(of[twin], of["J"]), "median_abs_log_error": float(error.abs().median()),
            "mean_log_error": float(error.mean()),
            "by_arm": {arm: rank(g[twin], g["J"]) for arm, g in of.groupby("arm", sort=False)}}


def gap_between_twins(of: pd.DataFrame, draws: int = 5000, seed: int = 20261228) -> dict:
    """How much better the twin that holds every request ranks the runs: Spearman's difference, with a 95% interval
    from schedules drawn with replacement."""
    wide = {c: of.pivot(index="number", columns="arm", values=c).to_numpy() for c in ("J", *TWINS)}
    rng, n = np.random.default_rng(seed), len(wide["J"])
    found = []
    for _ in range(draws):
        pick = rng.integers(n, size=n)
        live, holds, forgets = (stats.rankdata(wide[c][pick]) for c in ("J", *TWINS))
        found.append(np.corrcoef(holds, live)[0, 1] - np.corrcoef(forgets, live)[0, 1])
    low, high = np.quantile(found, (0.025, 0.975))
    return {"mean": agreement(of, "J_twin")["spearman"] - agreement(of, "J_forgets")["spearman"],
            "low": float(low), "high": float(high)}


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
    out = ["| claim | live | 95% interval | sd of the log ratio | worse in | p (Holm) | supported | expected | "
           "expected, forgets |", "|---|---:|---|---:|---:|---:|---|---:|---:|"]
    for c in (*CLAIMS, SAME):
        f = found[c.name]
        low, high = (f["low"], f["high"]) if "low" in f else (f["low90"], f["high90"])
        said = [percent(float(log_ratio(of, c.costs_more, c.than, twin).mean())) for twin in TWINS]
        more = f"{100 * f['worse']:.0f}% of schedules" if "worse" in f else "-"
        sign = "against" if "worse" in f else f"within {100 * MARGIN:.0f}% of"
        out.append(f"| **{c.name}** {seven_arms.LABELS[c.costs_more]} {sign} {seven_arms.LABELS[c.than]} | "
                   f"{percent(f['mean'])} | {percent(low)} to {percent(high)}{'' if 'low' in f else ' (90%)'} | "
                   f"{f['sd']:.3f} | {more} | {f['p_holm']:.2g} | {'yes' if f['supported'] else 'no'} | {said[0]} | "
                   f"{said[1]} |")
    return out


def twin_rows(of: pd.DataFrame, draws: int) -> list[str]:
    out = ["| twin | Spearman of J, all runs | typical error of J | mean error of J | Spearman per arm |",
           "|---|---:|---:|---:|---|"]
    for twin, name in TWINS.items():
        a = agreement(of, twin)
        each = ", ".join(f"{seven_arms.LABELS[arm]} {r:+.2f}" for arm, r in a["by_arm"].items())
        out.append(f"| {name} | {a['spearman']:+.3f} | {percent(a['median_abs_log_error'])} | "
                   f"{percent(a['mean_log_error'])} | {each} |")
    gap = gap_between_twins(of, draws)
    return [*out, "", f"The first ranks the runs better by {gap['mean']:.3f} (95% interval {gap['low']:.3f} to "
            f"{gap['high']:.3f}, schedules drawn with replacement)."]


def report(plan: Mapping, of: pd.DataFrame, kept: Mapping, title: str, draws: int = 5000) -> str:
    complete = of.groupby("number")["arm"].size().eq(len(seven_arms.ARMS)).sum()
    lost = "; ".join(f"{k}: {v}" for k, v in kept["incomplete"].items()) or "none"
    settings = [f"| {s} | " + " | ".join(" ".join(f"{x:g}" for x in arms[arm]) for arm in seven_arms.ARMS) + " |"
                for s, arms in plan["settings"].items()]
    return "\n".join([
        f"# {title}", "", f"Generated by `testbed/h11/h11_score.py`. {complete} of {len(plan['schedules'])} schedules, "
        f"each with its seven arms on one machine, {plan['seconds'] / 60:.0f} minutes per run. J = the cost of the "
        f"cores + {plan['kappa']:g} USD per late request. Ratios are geometric means over the schedules. Attempts "
        f"without seven measurements: {lost}.", "", "## The arms", "", *arm_rows(of), "", "## The claims", "",
        *(f"- **{c.name}**: {c.says}." for c in (*CLAIMS, SAME)), "", *claim_rows(of), "",
        "## The twins", "", *twin_rows(of, draws), "", "## The settings", "",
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
