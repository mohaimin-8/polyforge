"""WP14 counted a second time, from its raw rows and by its protocol's text (programme 2).

Written and published before the registered round was drawn, so before any result existed. It shares no code with the
campaign or its scorer (`wp14_campaign.py`, `wp14_score.py`): the sizes, seeds, configurations and tests below are
typed from PROTOCOL.md's sections 4 to 7 and from WP9's two `tuned.json` files. It decides nothing: the verdicts of H1
to H4 are the scorer's, and a difference between the two counts is a defect to be named in `DEVIATIONS.md`.

    python wp14_recount.py --results confirmatory --out CONFIRMATORY_RECOUNT.md
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import statistics
import sys
from dataclasses import dataclass
from datetime import datetime
from itertools import zip_longest
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np
from scipy import stats

HERE = Path(__file__).resolve().parent
PILOT = HERE.parent / "theory" / "data" / "dose_response_runs.csv.gz"
COMMIT, T0, ROUND = "23b718e289ee2821a2ea99a8fa71dc3559b36281", "2026-11-21T13:30:20Z", 34183619
GENESIS_S, PERIOD_S, DAY_S = 1692803367, 3, 86_400           # drand quicknet's first round, and the time to the next
WIDTHS, STRATA = (1, 2, 4, 8, 16), 4
LOADS = ("ai_cacheable", "ai_uncacheable", "agentic", "joint_stress", "mmpp_mixed")
MIXES = ("uniform", "premium_heavy", "besteffort_heavy", "whale")
TENANTS, GRANULARITIES, OTHERS = 8, ("overall", "per_class"), ("layers", "one_knob", "per_knob", "rules")
TALK, WORK = "conversation", "api_or_code"
FAMILY = {"azure2024/conv": TALK, "burstgpt/ChatGPT/conv": TALK, "burstgpt/GPT-4/conv": TALK, "azure2024/code": WORK,
          "burstgpt/ChatGPT/api": WORK, "burstgpt/GPT-4/api": WORK}
# WP9's configurations by plant and arm: the one for every workload, then the class that has one of its own.
CONFIGS = {"A": {"joint": (20, {TALK: 57}), "per_knob": (30, {}), "one_knob": (32, {TALK: 27}), "layers": (48, {}),
                 "rules": (12, {})},
           "B": {"joint": (8, {TALK: 40}), "per_knob": (10, {WORK: 51}), "one_knob": (47, {WORK: 51}),
                 "layers": (48, {WORK: 21}), "rules": (63, {TALK: 12})}}
ALPHA, RHO_MIN, SLOPES, MARGIN = 0.05, 0.8, (0.5, 1.5), 0.02
SCORERS_ORDERS, ORDERS, SIGNS, RESAMPLES, SEED = 10_000, 100_000, 100_000, 10_000, 20261228
HEADERS = ("| Hypothesis", "| width", "| plant", "|---")
SAME = ("Every cell of `SCORE.md`'s three tables is the same to the digits shown there. H2's p-value comes from other "
        "random orders, so it was compared within its own error.")

Row = Mapping[str, str]
Pair = tuple[Row, Row]


# --- the seal, the draw and the planned runs -------------------------------------------------------------------------

def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def seal_faults(root: Path) -> list[str]:
    """Files that are not as SHA256SUMS lists them: changed, lost, or added after the seal."""
    lines = [line.split("  ", 1) for line in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines()]
    listed = {name: digest for digest, name in lines}
    there = {p.relative_to(root).as_posix(): sha256(p.read_bytes()) for p in root.rglob("*") if p.is_file()}
    names = (listed.keys() | there.keys()) - {"SHA256SUMS"}
    return [f"{n} is not as it was sealed" for n in sorted(names) if listed.get(n) != there.get(n)]


def round_after(t0: str) -> int:
    """The first round due at or after T0 + 24 h."""
    earliest = datetime.fromisoformat(t0.replace("Z", "+00:00")).timestamp() + DAY_S
    return 1 + math.ceil((earliest - GENESIS_S) / PERIOD_S)


def draw_faults(draw: Mapping) -> list[str]:
    """What in the draw does not follow from the protocol's bytes, T0 and the round's signature (section 7)."""
    digest = sha256((HERE / "PROTOCOL.md").read_bytes())
    want = {"commit": COMMIT, "t0": T0, "round": round_after(T0), "protocol_sha256": digest,
            "randomness": sha256(bytes.fromhex(draw["signature"])),
            "master_seed": sha256(bytes.fromhex(digest + draw["randomness"]))}
    return [f"the draw's {k} is {draw.get(k)}, not {value}" for k, value in want.items() if draw.get(k) != value]


def first_bytes(master: bytes, identity: str) -> int:
    return int.from_bytes(hashlib.sha256(master + identity.encode("utf-8")).digest()[:8], "big")


def seed_of(master: bytes, identity: str) -> int:
    return first_bytes(master, identity) % (2**31 - 1)


def kappa_of(master: bytes, width: int, stratum: int) -> float:
    return 0.5 * (stratum + first_bytes(master, f"dose|kappa|w{width}|q{stratum}") / 2**64)


def classes_of(population: Mapping) -> dict[str, str]:
    """A workload's class: the stream family that carries the larger share of its demand."""
    def lead(tenants: Sequence[Mapping]) -> float:
        return math.fsum(t["rate_rps"] if FAMILY[t["stream"]] == TALK else -t["rate_rps"] for t in tenants)
    return {w["workload"]: TALK if lead(w["tenants"]) > 0 else WORK for w in population["workloads"]}


def configuration(plant: str, arm: str, kind: str, granularity: str) -> int:
    everywhere, by_class = CONFIGS[plant][arm]
    return everywhere if granularity == "overall" else by_class.get(kind, everywhere)


def planned(master: bytes, classes: Mapping[str, str]) -> dict[str, int]:
    """Every run of section 4 by its identity, with the seed that section 7 gives it."""
    dose = {f"dose|w{w}q{q}|{load}|{mix}|{search}": seed_of(master, f"dose|demand|{load}|{mix}")
            for w in WIDTHS for q in range(STRATA) for load in LOADS for mix in MIXES
            for search in ("joint", "decoupled")}
    comparison = {f"comp|{plant}|{arm}|c{configuration(plant, arm, kind, g)}|{name}":
                  seed_of(master, f"comp|demand|{name}")
                  for plant, arms in CONFIGS.items() for arm in arms for name, kind in classes.items()
                  for g in GRANULARITIES}
    return {**dose, **comparison}


# --- the rows --------------------------------------------------------------------------------------------------------

def read_rows(root: Path) -> list[Row]:
    out = []
    for path in sorted(root.glob("shard-*/rows.csv")):
        with path.open(newline="", encoding="utf-8") as f:
            out += list(csv.DictReader(f))
    return out


def completed(row: Row) -> bool:
    return not row["error"] and row["J"] not in ("", "nan")


def number(row: Row, name: str) -> float:
    return float(row[name])


def run_faults(rows: Sequence[Row], master: bytes, classes: Mapping[str, str]) -> list[str]:
    """Runs that are missing, there twice or not planned, and those with another seed or another kappa."""
    plan, there = planned(master, classes), [r["identity"] for r in rows]
    seeds = sum(int(r["seed"]) != plan.get(r["identity"]) for r in rows)
    regimes = {f"w{w}q{q}": kappa_of(master, w, q) for w in WIDTHS for q in range(STRATA)}
    kappas = sum(number(r, "kappa") != regimes.get(r["identity"].split("|")[1]) for r in rows if r["part"] == "dose")
    found = ((len(set(plan) - set(there)), "missing"), (len(set(there) - set(plan)), "not planned"),
             (len(there) - len(set(there)), "there twice"), (seeds, "with another seed than their identity gives"),
             (kappas, "with another kappa than the draw gives"))
    return [f"runs of the campaign: {n} {what}" for n, what in found if n]


def j_from_parts(row: Row) -> float:
    """Section 5's J of a comparison run, put together again."""
    usd = number(row, "total_cost_usd") / (number(row, "steps") * TENANTS)
    return usd / 0.01 + 2.0 * number(row, "mean_violation") + 0.5 * (1.0 - number(row, "mean_jain"))


def slip_faults(rows: Sequence[Row]) -> list[str]:
    runs = [r for r in rows if r["part"] == "comp" and completed(r)]
    wrong = sum(abs(j_from_parts(r) / number(r, "J") - 1.0) > 1e-9 for r in runs)
    return [f"{wrong} of {len(runs)} runs have another J than their cost, violation and fairness give"] if wrong else []


def pairs(rows: Sequence[Row], classes: Mapping[str, str], plant: str, arm: str, granularity: str) -> list[Pair]:
    """Per drawn workload whose two runs completed: the joint planner's row and the other arm's."""
    by_name = {r["identity"]: r for r in rows if completed(r)}

    def run(who: str, name: str) -> Row | None:
        return by_name.get(f"comp|{plant}|{who}|c{configuration(plant, who, classes[name], granularity)}|{name}")

    both = [(run("joint", name), run(arm, name)) for name in classes]
    return [(a, b) for a, b in both if a is not None and b is not None]


def gaps(found: Sequence[Pair], name: str = "J") -> np.ndarray:
    """The other arm's value less the joint planner's, per workload."""
    return np.array([number(b, name) - number(a, name) for a, b in found])


# --- statistics ------------------------------------------------------------------------------------------------------

def p_above(d: np.ndarray, bound: float) -> float:
    """One-sided t test that the mean lies above the bound; without any spread, whether it does."""
    if np.ptp(d) == 0:
        return 0.0 if d[0] > bound else 1.0
    return float(stats.ttest_1samp(d, bound, alternative="greater").pvalue)


def interval(d: np.ndarray, level: float) -> tuple[float, float]:
    if np.ptp(d) == 0:
        return float(d[0]), float(d[0])
    low, high = stats.t.interval(level, len(d) - 1, loc=d.mean(), scale=stats.sem(d))
    return float(low), float(high)


def holm(p: Mapping[str, float]) -> dict[str, float]:
    out, so_far = {}, 0.0
    for i, name in enumerate(sorted(p, key=p.__getitem__)):
        so_far = max(so_far, min(1.0, (len(p) - i) * p[name]))
        out[name] = so_far
    return out


def p_by_order(x: Sequence[float], y: Sequence[float]) -> float:
    """One-sided: how often the ranks of y, put in a random order, follow x at least as well as they do."""
    a, b = (stats.rankdata(v) - (len(v) + 1) / 2 for v in (x, y))
    shuffled = np.random.default_rng(SEED).permuted(np.tile(b, (ORDERS, 1)), axis=1)
    return float((1 + np.count_nonzero(shuffled @ a >= b @ a - 1e-9)) / (ORDERS + 1))


def p_by_signs(d: np.ndarray, draws: int = SIGNS) -> float:
    """One-sided: how often the mean is at least as large when chance sets every workload's sign."""
    rng, as_large, block = np.random.default_rng(SEED), 0, 10_000
    for start in range(0, draws, block):
        signs = 2.0 * rng.integers(0, 2, size=(min(block, draws - start), len(d))) - 1.0
        as_large += int(np.count_nonzero(signs @ d >= d.sum() - 1e-12))
    return (1 + as_large) / (draws + 1)


def resampled(d: np.ndarray) -> tuple[float, float]:
    """The middle 90% of the mean over workloads drawn again with replacement."""
    rng = np.random.default_rng(SEED)
    low, high = np.quantile(d[rng.integers(0, len(d), size=(RESAMPLES, len(d)))].mean(axis=1), (0.05, 0.95))
    return float(low), float(high)


# --- the tests -------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Regime:
    width: int
    kappa: float
    points: int
    index: float
    gain: float


def regime(width: int, kappa: float, found: Sequence[Pair]) -> Regime:
    """The mean index of the joint planner and the mean gain over design points whose two runs completed."""
    done = [(a, b) for a, b in found if completed(a) and completed(b)]
    return Regime(width, kappa, len(done), statistics.fmean(number(a, "index") for a, _ in done),
                  float(gaps(done).mean()))


def drawn_regimes(rows: Sequence[Row], master: bytes) -> list[Regime]:
    of = {r["identity"]: r for r in rows}
    points = [f"{load}|{mix}" for load in LOADS for mix in MIXES]
    out = [regime(w, kappa_of(master, w, q), [(of[f"dose|w{w}q{q}|{at}|joint"], of[f"dose|w{w}q{q}|{at}|decoupled"])
                                              for at in points])
           for w in WIDTHS for q in range(STRATA)]
    return sorted(out, key=lambda r: (r.width, r.kappa))


def pilot_regimes() -> list[Regime]:
    with gzip.open(PILOT, "rt", encoding="utf-8", newline="") as f:
        of = {(r["width"], r["kappa"], r["search"], r["workload"], r["tenant_mix"]): {**r, "error": ""}
              for r in csv.DictReader(f)}
    keys = sorted({k[:2] for k in of})
    return [regime(int(w), float(k), [(of[(w, k, "joint", load, mix)], of[(w, k, "decoupled", load, mix)])
                                      for load in LOADS for mix in MIXES]) for w, k in keys]


def shown(x: float, form: str = "+.4f") -> str:
    """A number as the scorer's report prints it, with one sign for a zero."""
    return format(x, form).replace("-0.0000", "+0.0000")


def yes(answer: bool) -> str:
    return "yes" if answer else "no"


def theorem_row(rows: Sequence[Row]) -> str:
    done = [r for r in rows if r["part"] == "dose" and completed(r)]
    logged, checked, broken = (int(sum(number(r, c) for r in done))
                               for c in ("decisions", "theorem_applies", "theorem_violations"))
    return (f"| H1 | Theorem 1 on every logged decision where it applies | {broken} violations in the {checked:,} of "
            f"{logged:,} logged decisions it applies to | | | {yes(checked > 0 and broken == 0)} |")


def regime_tables(regimes: Sequence[Regime]) -> tuple[float, float, list[str]]:
    """H2's rank correlation, its calibration slope and the table by regime."""
    pilot = statistics.linear_regression(*zip(*((r.index, r.gain) for r in pilot_regimes())))
    predicted = [pilot.intercept + pilot.slope * r.index for r in regimes]
    rho = stats.spearmanr([r.index for r in regimes], [r.gain for r in regimes]).statistic
    slope = statistics.linear_regression(predicted, [r.gain for r in regimes]).slope
    return float(rho), slope, [f"| {r.width} | {r.kappa:.3f} | {r.points} | {r.index:.4f} | {shown(r.gain)} | "
                               f"{shown(g)} |" for r, g in zip(regimes, predicted)]


def comparison_row(name: str, d: np.ndarray, margin: float | None, p: float, adjusted: float) -> str:
    """H3's row (with a margin) or H4's."""
    plant, levels = ("A", (0.90, 0.95)) if margin is not None else ("B", (0.95,))
    test = "one-sided paired t" if margin is None else f"TOST, margin {margin:.4f}"
    around = "; ".join("{:.0f}% CI [{}, {}]".format(100 * v, *map(shown, interval(d, v))) for v in levels)
    return (f"| {name} | {test}: J(per_knob) - J(joint), plant {plant}, overall, n {len(d)} | {shown(d.mean())} "
            f"({around}) | {p:.4f} | {adjusted:.4f} | {yes(adjusted < ALPHA)} |")


def arm_row(found: Sequence[Pair], plant: str, granularity: str, arm: str) -> str:
    d = gaps(found)
    low, high = interval(d, 0.95)
    joint = statistics.fmean(number(a, "J") for a, _ in found)
    return (f"| {plant} | {granularity} | {arm} | {len(d)} | {joint:.4f} | {shown(d.mean())} "
            f"[{shown(low)}, {shown(high)}] | {shown(gaps(found, 'total_cost_usd').mean())} | "
            f"{shown(gaps(found, 'mean_violation').mean())} |")


# --- one count of everything ----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Count:
    runs: int
    failed: int
    populations: int
    faults: list[str]
    rows: list[str]
    differences: list[str]
    beside: list[str]


def orders_differ(ours: float, theirs: float) -> list[str]:
    """H2's p-value is a share of random orders: the scorer's has to lie within four standard errors of ours."""
    error = math.sqrt(ours * (1 - ours) * (1 / SCORERS_ORDERS + 1 / ORDERS))
    near = abs(ours - theirs) <= 4 * error + 1 / SCORERS_ORDERS
    return [] if near else [f"H2's p-value: here {ours:.5f}, in the report {theirs:.5f}"]


def against(ours: Sequence[str], report: str) -> list[str]:
    """Rows of the scorer's tables that say something else than this count."""
    theirs = [x.replace("-0.0000", "+0.0000") for x in report.splitlines()
              if x.startswith("| ") and not x.startswith(HEADERS)]
    return [f"here `{a}`, in the report `{b}`" for a, b in zip_longest(ours, theirs) if a != b]


def without_students_t(a: np.ndarray, margin: float, b: np.ndarray) -> list[str]:
    low, high = resampled(a)
    same = [int(np.count_nonzero(d == 0)) for d in (a, b)]
    return [f"- H3: over {RESAMPLES:,} draws of the workloads with replacement, the middle 90% of the mean difference "
            f"is {shown(low, '+.5f')} to {shown(high, '+.5f')}; the margin is {margin:.5f} either way "
            f"(inside: {yes(-margin < low and high < margin)}).",
            f"- H4: with every workload's sign set by chance, {SIGNS:,} times, p = {p_by_signs(b):.4f}.",
            f"- The two planners have exactly the same J on {same[0]} of {len(a)} workloads in plant A and on "
            f"{same[1]} of {len(b)} in plant B."]


def count(root: Path) -> Count:
    draw = json.loads((root / "draw" / "draw.json").read_text(encoding="utf-8"))
    master, rows = bytes.fromhex(draw["master_seed"]), read_rows(root)
    drawn = {p.read_bytes() for p in root.glob("shard-*/population.json")}
    classes = classes_of(json.loads((root / "shard-0" / "population.json").read_text(encoding="utf-8")))
    faults = [*seal_faults(root), *draw_faults(draw), *run_faults(rows, master, classes), *slip_faults(rows)]
    if any("missing" in x for x in faults):              # the protocol scores nothing before every run is there
        return Count(len(rows), 0, len(drawn), faults, [], ["not counted"], [])
    regimes = drawn_regimes(rows, master)
    rho, slope, by_regime = regime_tables(regimes)
    theirs = json.loads((root / "score" / "score.json").read_text(encoding="utf-8"))["hypotheses"]["H2"]["p"]
    on_a, on_b = (pairs(rows, classes, plant, "per_knob", "overall") for plant in "AB")
    a, b, margin = gaps(on_a), gaps(on_b), MARGIN * statistics.fmean(number(x, "J") for x, _ in on_a)
    p = {"H2": theirs, "H3": max(p_above(a, -margin), p_above(-a, -margin)), "H4": p_above(b, 0.0)}
    adjusted = holm(p)
    holds = rho >= RHO_MIN and adjusted["H2"] < ALPHA and SLOPES[0] <= slope <= SLOPES[1]
    table = [theorem_row(rows),
             f"| H2 | Spearman rho of gain on mean index over {len(regimes)} regimes; calibration slope | rho "
             f"{rho:.3f}; slope {slope:.3f} | {theirs:.4f} | {adjusted['H2']:.4f} | {yes(holds)} |",
             comparison_row("H3", a, margin, p["H3"], adjusted["H3"]),
             comparison_row("H4", b, None, p["H4"], adjusted["H4"]), *by_regime,
             *(arm_row(pairs(rows, classes, plant, arm, g), plant, g, arm)
               for plant in CONFIGS for g in GRANULARITIES for arm in OTHERS)]
    own_p = p_by_order([r.index for r in regimes], [r.gain for r in regimes])
    report = (root / "score" / "SCORE.md").read_text(encoding="utf-8")
    return Count(len(rows), sum(not completed(r) for r in rows), len(drawn), faults, table,
                 [*orders_differ(own_p, theirs), *against(table, report)], without_students_t(a, margin, b))


def text_of(found: Count) -> str:
    listed = [f"- {x}" for x in found.faults] or [
        "- The seal, the draw, the list of runs, their seeds and kappas, and J put together again from its cost, "
        "violation and fairness: no fault found."]
    same = [f"- {x}" for x in found.differences] or [SAME]
    return "\n".join([
        "# WP14, counted a second time", "",
        "Generated by `research/registration/wp14_recount.py`, which was published before the round was drawn and "
        "shares no code with the campaign or its scorer. It decides nothing: the verdicts are the scorer's.", "",
        "## The runs", "", f"- {found.runs:,} runs, {found.failed} of them failed; {found.populations} version(s) of "
        "the drawn workloads in the shards.", *listed, "",
        "## The tests", "", "| Hypothesis | Test | Estimate | p | Holm p | Supported |", "|---|---|---|---:|---:|---|",
        *found.rows[:4], "", "## Against the scorer's report", "", *same, "",
        "## Without Student's distribution (not registered; planned before the draw)", "", *found.beside, ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", type=Path, required=True, help="the workflow's `confirmatory` artifact, unpacked")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    found = count(args.results)
    args.out.write_text(text_of(found), encoding="utf-8", newline="\n")
    print(args.out.read_text(encoding="utf-8"))
    return 1 if found.faults or found.differences else 0


if __name__ == "__main__":
    sys.exit(main())
