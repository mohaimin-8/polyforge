"""H11 counted a second time, from its raw runs and by its protocol's text (programme 2).

Written and published while the campaign ran, before anybody had seen a result of it. It shares no code with the
campaign's own scorer (`testbed/h11/h11_score.py`) and uses the standard library alone: the cores are added up again
from the looks at the pods, every rule for a run that counts is checked again on its record, and the t tests, Holm's
correction, the rank correlations and their intervals are worked out here. It decides nothing. The verdicts of H11 are
the scorer's; a difference between the two is a defect to be named in `DEVIATIONS_H11.md`.

    python recount.py --plan ../h11/main_plan.json --runs ../h11/main/runs --expected ../h11/main_expected.csv \
        --report ../h11/main/H11.md --title "H11" --out RECOUNT.md
"""

from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import json
import math
import random
import re
import statistics
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Mapping, Sequence

ARMS = {"joint": "joint", "forgets": "joint, no memory", "order": "pods first, then CPU", "apart": "pods and CPU apart",
        "keda": "KEDA", "keda_vpa": "KEDA + VPA", "fixed": "fixed plan"}
PLANNERS = ("joint", "forgets", "order", "apart")
CORE_HOUR_USD, LATE_USD, SECONDS = 0.1315, 2e-5, 2400.0
CALIBRATED_MB_S, SERVICE_CORES = 2056.5, 3.29      # calibration/machine.json, calibration/node_cpu.json
MARGIN = math.log(1.1)
CLAIMS = (("H11a", "apart", "joint", "more"), ("H11b", "apart", "order", "more"),
          ("H11c", "order", "joint", "more"), ("H11d", "forgets", "joint", "more"),
          ("H11e", "keda_vpa", "keda", "more"), ("H11f", "fixed", "joint", "more"),
          ("H11g", "keda", "joint", "equal"), ("H11h", "forgets", "joint", "equal"))
RANK_TARGET, ERROR_TARGET, DRAWS, SEED = 0.8, 0.10, 5000, 20261228
DECISION_S, FIRST_WORD_S, LAST_FIRST_WORD_S, LONGEST_GAP_S = 30.0, 30.0, 90.0, 30.0
DECISIONS = int((SECONDS - 40.0) / DECISION_S) + 1      # of a planner that begins 40 s after the load's start
SAME = ("Every ratio, interval, p-value and verdict of H11a to H11h, and every value and verdict of H11i and H11j, is "
        "the same to the digits shown there. The intervals of the last two come from other random draws.")


# --- one run ---------------------------------------------------------------------------------------------------------

def core_seconds(readings: Sequence[Sequence[float]], seconds: float) -> float:
    """The cores that the service held, each look's until the next one, between the load's start and its end."""
    if readings[0][0] > 0.0:
        raise ValueError(f"nobody looked at the pods at the start: the first look came at {readings[0][0]} s")
    if readings[-1][0] < seconds:
        raise ValueError(f"nobody looked at the pods at the end: the last look came at {readings[-1][0]} s")
    ends = [r[0] for r in readings[1:]]
    return sum(max(0.0, min(end, seconds) - max(r[0], 0.0)) * r[3] for r, end in zip(readings, ends))


@dataclass(frozen=True)
class Run:
    arm: str
    j: float
    late: int
    requests: int
    raw: Mapping


def read_json(path: Path) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def read_run(path: Path) -> Run:
    raw = read_json(path)
    late = raw["load"]["requests"] - raw["load"]["on_time"]
    usd = core_seconds(raw["readings"], raw["seconds"]) / 3600 * CORE_HOUR_USD
    return Run(raw["arm"], usd + LATE_USD * late, late, raw["load"]["requests"], raw)


def read_runs(folder: Path, plan: Mapping) -> dict[int, dict[str, Run]]:
    """Per schedule that has all of its seven runs, the runs by arm."""
    out = {}
    for s in plan["schedules"]:
        own = folder / str(s["number"])
        paths = {a: own / f"{a}.json.gz" for a in ARMS}
        if all(p.exists() for p in paths.values()):
            out[s["number"]] = {a: read_run(p) for a, p in paths.items()}
    return out


def controller_objections(raw: Mapping) -> list[str]:
    """What speaks against a run's controller: it began early or late, was restarted, missed or read too little."""
    if raw["arm"] in PLANNERS:
        times = [d["t"] for d in raw["planner"]["decisions"]]
        first, missed, errors = (times[0] if times else math.inf), DECISIONS - len(times), raw["planner"]["errors"]
        found = [(raw["helper_restarts"] > 0, "the planner's pod restarted"),
                 (missed > 2, f"the planner missed {missed} decisions"),
                 (errors > 2, f"the planner could not read its data {errors} times")]
    elif raw["autoscalers"] is not None:
        first = math.inf if raw["controllers_s"] is None else raw["controllers_s"]
        ready = {c["type"]: c["status"] for o in raw["autoscalers"]["scaledobject"] for c in o["conditions"]}
        found = [(ready.get("Ready") != "True", "KEDA could not read the rate")]
        if raw["arm"] == "keda_vpa":
            told = [c["type"] for o in raw["autoscalers"]["vpa"] for c in o["conditions"] if c["status"] == "True"]
            found += [("RecommendationProvided" not in told, "the VPA read nothing and recommended nothing")]
    else:
        return []
    found += [(first < FIRST_WORD_S, f"the controller began early, after {first:.0f} s"),
              (first > LAST_FIRST_WORD_S, f"the controller began late, after {first:.0f} s")]
    return [text for bad, text in found if bad]


def objections(raw: Mapping) -> list[str]:
    """Section 4's reasons against a run, looked for once more in its record."""
    looks = [r[0] for r in raw["readings"]]
    gap = max(b - a for a, b in zip(looks, looks[1:]))
    sent, planned = raw["load"]["requests"], raw["planned"]
    found = [(raw["k6_job"] != "Succeeded" or bool(raw["k6_error"]), "k6 failed"),
             (abs(sent - planned) > 0.01 * planned, f"{sent} requests instead of {planned:.0f}"),
             (gap > LONGEST_GAP_S, f"{gap:.0f} s between two looks at the pods")]
    return [text for bad, text in found if bad] + controller_objections(raw)


def machine_objections(machine: Mapping) -> list[str]:
    """Section 2's reasons against a machine: another processor, another speed, another share for the service."""
    speed, cores = machine["sha256_mb_s"]["alone"] / CALIBRATED_MB_S, machine["node"]["node_cpu"]
    found = [(machine["processor"]["Model name"] != "Neoverse-N2", f"it is a {machine['processor']['Model name']}"),
             (abs(speed - 1.0) > 0.05, f"it hashes at {speed:.2f} of the calibrated speed"),
             (abs(cores - SERVICE_CORES) > 1e-9, f"it leaves the service {cores} cores")]
    return [text for bad, text in found if bad]


def odd_machines(folder: Path, runs: Iterable[int]) -> list[str]:
    said = {n: machine_objections(read_json(folder / str(n) / "machine.json.gz")) for n in runs}
    return [f"schedule {n}: {'; '.join(x)}" for n, x in said.items() if x]


def unplanned(plan: Mapping, runs: Mapping[int, Mapping[str, Run]]) -> list[str]:
    """Schedules whose runs are not the planned demand, or not back to back in the planned order."""
    out = []
    for s in plan["schedules"]:
        arms = runs.get(s["number"])
        if arms is None:
            out.append(f"schedule {s['number']}: no seven runs")
            continue
        demand = {k: s[k] for k in ("shape", "sigma", "seed")}
        began = sorted((r.raw["load"]["began"], a) for a, r in arms.items())
        apart = min(b[0] - a[0] for a, b in zip(began, began[1:]))
        if any(r.raw["demand"] != demand for r in arms.values()):
            out.append(f"schedule {s['number']}: another demand than the planned one")
        elif [a for _, a in began] != list(s["order"]) or apart < SECONDS:
            out.append(f"schedule {s['number']}: another order than the planned one, or runs that overlap")
    return out


# --- statistics ------------------------------------------------------------------------------------------------------

def beta_fraction(a: float, b: float, x: float) -> float:
    """The continued fraction of the incomplete beta function, by Lentz's method."""
    tiny = 1e-300
    c, d = 1.0, 1.0 / max(1.0 - (a + b) * x / (a + 1.0), tiny)
    h = d
    for m in range(1, 1000):
        for num in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                    -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1.0 / ((1.0 + num * d) or tiny)
            c = (1.0 + num / c) or tiny
            h *= c * d
        if abs(c * d - 1.0) < 1e-15:
            return h
    raise ArithmeticError("the continued fraction did not settle")


def incomplete_beta(a: float, b: float, x: float) -> float:
    if x in (0.0, 1.0):
        return x
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * beta_fraction(a, b, x) / a
    return 1.0 - front * beta_fraction(b, a, 1.0 - x) / b


def t_tail(t: float, df: int) -> float:
    """P(T > t) of Student's distribution."""
    half = 0.5 * incomplete_beta(df / 2.0, 0.5, df / (df + t * t))
    return half if t >= 0 else 1.0 - half


def t_quantile(q: float, df: int) -> float:
    low, high = 0.0, 1e3
    for _ in range(200):
        mid = (low + high) / 2
        low, high = (mid, high) if 1.0 - t_tail(mid, df) < q else (low, mid)
    return (low + high) / 2


def mean_and_error(d: Sequence[float]) -> tuple[float, float]:
    return statistics.fmean(d), statistics.stdev(d) / math.sqrt(len(d))


def p_more(d: Sequence[float]) -> float:
    """One-sided: is the mean above zero?"""
    m, se = mean_and_error(d)
    return t_tail(m / se, len(d) - 1)


def p_equal(d: Sequence[float]) -> float:
    """Two one-sided tests: is the mean above -log 1.1 and below log 1.1? The larger p-value counts."""
    m, se = mean_and_error(d)
    return max(t_tail((m + MARGIN) / se, len(d) - 1), t_tail((MARGIN - m) / se, len(d) - 1))


def holm(p: Mapping[str, float]) -> dict[str, float]:
    out, so_far = {}, 0.0
    for i, name in enumerate(sorted(p, key=p.__getitem__)):
        so_far = max(so_far, min(1.0, (len(p) - i) * p[name]))
        out[name] = so_far
    return out


def ranks(values: Sequence[float]) -> list[float]:
    """Average ranks: equal values share theirs."""
    ordered = sorted(values)
    return [(bisect.bisect_left(ordered, v) + bisect.bisect_right(ordered, v) + 1) / 2 for v in values]


def spearman(a: Sequence[float], b: Sequence[float]) -> float:
    return statistics.correlation(ranks(a), ranks(b))


# --- the claims ------------------------------------------------------------------------------------------------------

def claims(runs: Mapping[int, Mapping[str, Run]]) -> dict[str, dict]:
    d = {c: [math.log(arms[a].j / arms[b].j) for arms in runs.values()] for c, a, b, _ in CLAIMS}
    p = holm({c: (p_more if kind == "more" else p_equal)(d[c]) for c, _, _, kind in CLAIMS})
    out = {}
    for c, a, b, kind in CLAIMS:
        m, se = mean_and_error(d[c])
        half = t_quantile(0.975 if kind == "more" else 0.95, len(d[c]) - 1) * se
        out[c] = {"arms": (a, b), "kind": kind, "ratio": math.exp(m) - 1, "p": p[c], "supported": p[c] <= 0.05,
                  "interval": (math.exp(m - half) - 1, math.exp(m + half) - 1)}
    return out


def shown(claim: Mapping) -> tuple[str, str, str, str]:
    """A claim's ratio, interval, corrected p-value and verdict as the scorer's report prints them."""
    low, high = claim["interval"]
    interval = f"{100 * low:+.1f}% to {100 * high:+.1f}%" + ("" if claim["kind"] == "more" else " (90%)")
    return f"{100 * claim['ratio']:+.1f}%", interval, f"{claim['p']:.2g}", "yes" if claim["supported"] else "no"


def differences(counted: Mapping[str, Mapping], report: str) -> list[str]:
    """Claims whose row in the scorer's report says something else than this count."""
    out = []
    for name, claim in counted.items():
        row = next((x for x in report.splitlines() if re.match(rf"\| \*\*{name}\*\* .* \| [+-]", x)), "")
        cells = [c.strip() for c in row.strip("|").split("|")]
        theirs = tuple(cells[i] for i in (1, 2, 5, 6)) if len(cells) > 6 else ()
        if theirs != shown(claim):
            out.append(f"{name}: here {shown(claim)}, in the report {theirs}")
    return out


# --- the twins -------------------------------------------------------------------------------------------------------

def read_expected(path: Path) -> dict[tuple[int, str], tuple[float, float]]:
    """(schedule, arm) -> J by the twin that holds every request, J by the one that forgets."""
    with path.open(newline="", encoding="utf-8") as f:
        return {(int(r["number"]), r["arm"]): (float(r["J"]), float(r["J_forgets"])) for r in csv.DictReader(f)}


def agreement(rows: Sequence[tuple[float, float, float]]) -> tuple[float, float, float, float]:
    """Of (live, holds, forgets): each twin's rank correlation, then each one's typical error."""
    live, holds, forgets = zip(*rows)
    typical = [math.expm1(statistics.median(abs(math.log(x / e)) for x, e in zip(live, twin)))
               for twin in (holds, forgets)]
    return spearman(holds, live), spearman(forgets, live), typical[0], typical[1]


def middle(values: Iterable[float]) -> tuple[float, float]:
    """The middle 95% of the draws."""
    v = sorted(values)
    return v[round(0.025 * (len(v) - 1))], v[round(0.975 * (len(v) - 1))]


def twins(runs: Mapping[int, Mapping[str, Run]], expected: Mapping[tuple[int, str], tuple[float, float]],
          draws: int = DRAWS) -> dict:
    by_schedule = {n: [(r.j, *expected[(n, a)]) for a, r in arms.items()] for n, arms in runs.items()}
    rng, numbers = random.Random(SEED), list(by_schedule)
    found = agreement([x for rows in by_schedule.values() for x in rows])
    drawn = [agreement([x for n in rng.choices(numbers, k=len(numbers)) for x in by_schedule[n]]) for _ in range(draws)]
    interval: Callable[[Callable], tuple[float, float]] = lambda f: middle(map(f, drawn))
    holds = {"rank": found[0], "error": found[2], "rank_interval": interval(lambda x: x[0]),
             "error_interval": interval(lambda x: x[2])}
    less = {"rank": found[0] - found[1], "error": found[2] - found[3],
            "rank_interval": interval(lambda x: x[0] - x[1]), "error_interval": interval(lambda x: x[2] - x[3])}
    return {"holds": holds, "forgets": {"rank": found[1], "error": found[3]}, "less": less,
            "H11i": holds["rank_interval"][0] >= RANK_TARGET and holds["error_interval"][1] <= ERROR_TARGET,
            "H11j": less["rank_interval"][0] > 0 and less["error_interval"][1] < 0}


def twin_differences(found: Mapping, report: str) -> list[str]:
    """The twins' two verdicts and point values against the report; the intervals come from other draws."""
    out = []
    for name, x, rank, error in (("H11i", found["holds"], "{:.3f}", "{:.1f}%"),
                                 ("H11j", found["less"], "{:+.3f}", "{:+.1f} points")):
        row = next((r for r in report.splitlines() if re.match(rf"\| \*\*{name}\*\* .*\|", r)), "")
        ours = (rank.format(x["rank"]), error.format(100 * x["error"]), "yes" if found[name] else "no")
        cells = [c.strip() for c in row.strip("|").split("|")]
        same = [c.startswith(x) for c, x in zip(cells[1:4], ours)]
        if len(same) < 3 or not all(same):
            out.append(f"{name}: here {ours}, in the report {tuple(cells[1:4])}")
    return out


# --- the report ------------------------------------------------------------------------------------------------------

def run_lines(plan: Mapping, runs: Mapping[int, Mapping[str, Run]], odd: Sequence[str]) -> list[str]:
    every = [(n, a, r) for n, arms in runs.items() for a, r in arms.items()]
    numbers = re.compile(r"(, after)? ?[0-9.]+( s\b| times)?")
    against = Counter(numbers.sub("", x) for _, _, r in every for x in objections(r.raw))
    worst = max(abs(r.j - r.raw["J"]) / r.raw["J"] for _, _, r in every)
    return ["## The runs", "",
            f"- {len(runs)} of {len(plan['schedules'])} schedules have their seven runs. Not as planned: "
            f"{'; '.join(unplanned(plan, runs)) or 'none'}.",
            f"- Machines that the protocol would have refused: {'; '.join(odd) or 'none'}.",
            f"- The protocol's reasons against a run, looked for again in {len(every)} records: "
            f"{'; '.join(f'{why} ({k} runs)' for why, k in against.items()) or 'none found'}.",
            f"- J, with the cores added up again, lies at most {100 * worst:.2f}% from the run's own. The record keeps "
            "the times of the looks to a tenth of a second.", ""]


def claim_lines(counted: Mapping[str, Mapping], found: Mapping, apart: Sequence[str]) -> list[str]:
    out = ["## The claims", "", "| claim | ratio | interval | p (Holm) | supported |", "|---|---:|---|---:|---|"]
    for c, x in counted.items():
        a, b = (ARMS[arm] for arm in x["arms"])
        out.append(f"| **{c}** {a} against {b} | {' | '.join(shown(x))} |")
    out += ["", "| claim | rank correlation | typical error | supported |", "|---|---|---|---|"]
    for name, title, x, unit in (("H11i", "the twin that holds every request", found["holds"], "%"),
                                 ("H11j", "the same, less the twin that forgets", found["less"], " points")):
        (a, b), (c, d) = x["rank_interval"], x["error_interval"]
        out.append(f"| **{name}** {title} | {x['rank']:+.3f} ({a:+.3f} to {b:+.3f}) | {100 * x['error']:+.1f}{unit} "
                   f"({100 * c:+.1f} to {100 * d:+.1f}) | {'yes' if found[name] else 'no'} |")
    return [*out, "", "## Against the scorer's report", "",
            *([f"- {x}" for x in apart] or [SAME]), ""]


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--plan", "--runs", "--expected", "--report", "--out"):
        ap.add_argument(name, type=Path, required=True)
    ap.add_argument("--title", required=True)
    args = ap.parse_args(argv)
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    runs, report = read_runs(args.runs, plan), args.report.read_text(encoding="utf-8")
    counted, found = claims(runs), twins(runs, read_expected(args.expected))
    apart = [*differences(counted, report), *twin_differences(found, report)]
    text = "\n".join([f"# {args.title}, counted a second time", "",
                      "Generated by `testbed/h11_recount/recount.py`, which shares no code with the scorer. It decides "
                      "nothing: the verdicts are the scorer's.", "",
                      *run_lines(plan, runs, odd_machines(args.runs, runs)),
                      *claim_lines(counted, found, apart)])
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 1 if apart else 0


if __name__ == "__main__":
    sys.exit(main())
