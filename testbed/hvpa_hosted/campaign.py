"""The registered campaign on hosted machines (programme 2, H11): its plan, and its score.

  plan   every regime of the twin's grid, `schedules` of them each, every schedule run once by each of the four arms
         on one machine. Schedule k of the p-th regime has demand shape (k + p) mod 6 and four_arms.py's row of orders
         moved on by p, so in 24 schedules every regime meets every pair of a shape and a row once, and the nine
         schedules with one k hold every shape. The seed of a demand is H8's (main_runs.identity) from the draw.
         Written once, committed before any run.
  score  two families of tests, with Holm's correction in each:
           claims   main_design.json's, made and decided as H9's and H10's (load_score.py): one-sided t tests over k
                    of sums of the arms' J, summed over the regimes a claim is about. A claim with several sums
                    stands on the weakest;
           account  what tells where joint control gains: account.py's two tests on the per-knob planner's own log,
                    and whether the twin's predicted gains rank the measured ones over the regimes.
         Below them, what each arm did, without a test. Writes score.json and SCORE.md.

    python campaign.py plan --out main_plan.json
    python campaign.py score --runs main_runs --out main_score
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import sys
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for p in (HERE, HERE.parent / "hvpa", REPO / "research" / "hvpa", REPO / "research" / "registration"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import account  # noqa: E402
import four_arms  # noqa: E402
import load_score as h9  # noqa: E402
import main_runs  # noqa: E402
import main_score  # noqa: E402
import pilot  # noqa: E402
import seeds  # noqa: E402
import small_draw  # noqa: E402

PROTOCOL = REPO / "research" / "registration" / "PROTOCOL_HOSTED.md"
DRAW = PROTOCOL.with_name("HOSTED_DRAW.json")
PREDICTIONS = HERE / "calibration" / "predictions.json"
PLAN, DESIGN = HERE / "main_plan.json", HERE / "main_design.json"
NAMES = {"A4": "joint", "A3": "per-knob", "A1": "HPA on CPU + VPA", "A2": "HPA on the rate + VPA"}
READINGS = ("J", "cost", "attainment", "resizes", "reversals")
TWIN_CLAIM = "over the regimes, the twin's predicted gains against the per-knob planner rank the measured ones"


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def digest(data: object) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def regime_name(regime: Mapping) -> str:
    return f"w{regime['width']} s{regime['sigma']}"


# --- The plan ---------------------------------------------------------------

def schedule(k: int, place: int, regime: tuple[int, float], master: str, shapes: Sequence[str]) -> dict:
    row = (k + k // four_arms.BLOCK + place) % len(four_arms.ORDERS)
    return {"k": k, "shape": shapes[(k + place) % len(shapes)], "order": list(four_arms.ORDERS[row]),
            "seed": seeds.run_seed(master, main_runs.identity(*regime, k))}


def make_plan(design: Mapping, predictions: Mapping, draw: Mapping) -> dict:
    import workloads

    n, shapes = int(design["schedules"]), workloads.all_shapes()
    if n % (2 * four_arms.BLOCK):
        raise SystemExit(f"{n} schedules per regime do not hold every pair of a shape and an order equally often")
    regimes = four_arms.regimes(four_arms.every_regime(predictions))
    return {"design": "H11, the registered campaign on hosted machines: testbed/hvpa_hosted/campaign.py",
            "predictions_sha256": digest(predictions),
            "draw": {key: draw[key] for key in ("round", "master_seed", "protocol_sha256")},
            "regimes": [{"width": w, "sigma": s, "targets": targets,
                         "schedules": [schedule(k, place, (w, s), draw["master_seed"], shapes) for k in range(n)]}
                        for place, (w, s, targets, _) in enumerate(regimes)]}


# --- The score --------------------------------------------------------------

def runs_table(plan: Mapping, runs: Path) -> pd.DataFrame:
    """One row per run of the plan, in load_score.py's terms: a setting is a regime, a workload its schedule. A run
    without a measurement has no numbers."""
    rows = []
    for r in plan["regimes"]:
        for sc, arm in itertools.product(r["schedules"], four_arms.ARMS):
            rec = main_score.record(runs, r["width"], r["sigma"], sc["k"], arm)
            row = {"setting": regime_name(r), "workload": sc["k"], "arm": arm}
            rows.append(row if rec is None else {
                **row, "J": pilot.j_live(rec), "attainment": rec["k6"]["attainment"],
                **{name: rec["watch"][name] for name in ("cost", "resizes", "reversals")}})
    return pd.DataFrame(rows, columns=["setting", "workload", "arm", *READINGS])


def in_h9s_terms(test: Mapping) -> dict:
    """The design's test, each of its sums written out for every regime it is about."""
    return {**test, "measure": "J", "contrasts": [dict.fromkeys(test["regimes"], s) for s in test["sums"]]}


def measured_gains(table: pd.DataFrame, arm: str) -> dict[str, float]:
    """regime -> the mean of 1 - J(joint) / J(arm) over the schedules that have both runs, as the twin predicts it."""
    by = table.pivot(index=["setting", "workload"], columns="arm", values="J")[[arm, "A4"]].dropna()
    return (1 - by["A4"] / by[arm]).groupby("setting", sort=False).mean().to_dict()


def twin_test(table: pd.DataFrame, predictions: Mapping) -> dict:
    """Spearman's correlation of predicted and measured gains over the regimes; p is exact, over every order."""
    predicted = {regime_name(r): r["gain_vs_A3"] for r in predictions["regimes"]}
    measured = measured_gains(table, "A3")
    names = [name for name in predicted if name in measured]
    a, b = (stats.rankdata([of[name] for name in names]) for of in (predicted, measured))
    a, b = a - a.mean(), b - b.mean()
    scale = math.sqrt((a @ a) * (b @ b))
    if not scale:
        return {"value": math.nan, "ci95": [math.nan, math.nan], "p": 1.0}
    orders = np.array(list(itertools.permutations(range(len(names)))), dtype=np.int8)
    p = float(np.mean(a[orders] @ b >= a @ b - 1e-9))
    return {"value": float(a @ b) / scale, "ci95": [math.nan, math.nan], "p": p}


def account_tests(plan: Mapping, runs: Path, table: pd.DataFrame, predictions: Mapping, alpha: float) -> dict:
    """account.py's two tests and the twin's, with Holm's correction over the three."""
    rows = account.logged(plan, runs)
    found = {**account.tests(rows, alpha),
             "twin": {"claim": TWIN_CLAIM, "schedules": len(rows), **twin_test(table, predictions)}}
    adjusted = main_score.stats.holm({name: t["p"] for name, t in found.items()}, list(found))
    return {"tests": {name: {**t, "p_holm": adjusted[name], "supported": adjusted[name] < alpha}
                      for name, t in found.items()},
            "without_loss": sum(r.without_loss for r in rows)}


def score(plan: Mapping, runs: Path, design: Mapping, predictions: Mapping) -> dict:
    if plan["predictions_sha256"] != digest(predictions):
        raise SystemExit("the plan was made from other twin predictions than these")
    table, alpha = runs_table(plan, runs), float(design["alpha"])
    tests = {name: in_h9s_terms(test) for name, test in design["tests"].items()}
    arms = table.groupby(["setting", "arm"], sort=False)
    means = arms[list(READINGS)].mean().assign(runs=arms["J"].count()).reset_index()
    return {"alpha": alpha, "runs": int(table.J.count()), "planned": len(table),
            "claims": h9.score(table, {"alpha": alpha, "tests": tests}),
            "account": account_tests(plan, runs, table, predictions, alpha),
            "gains": {arm: measured_gains(table, arm) for arm in NAMES if arm != "A4"},
            "arms": means.to_dict("records")}


# --- The report -------------------------------------------------------------

def in_words(weights: Mapping[str, float]) -> str:
    """{"A3": 1, "A4": -1.02} as "J(per-knob) − 1.02 J(joint)"."""
    terms = [f"{'−' if w < 0 else '+'} {'' if abs(w) == 1 else f'{abs(w):g} '}J({NAMES[arm]})"
             for arm, w in weights.items()]
    return " ".join(terms).removeprefix("+ ")


def claims_table(found: Mapping[str, Mapping], regimes: int) -> list[str]:
    L = ["| # | claim | regimes | sum tested, the weakest | schedules per regime | left out | mean | 95% CI | p | "
         "Holm p | supported |", "|---|---|---|---|---:|---:|---:|---|---:|---:|---|"]
    for name, r in found.items():
        about = "all" if len(r["regimes"]) == regimes else ", ".join(r["regimes"])
        weights = next(iter(r["contrast"].values()))
        L.append(f"| **{name}** | {r['claim']} | {about} | {in_words(weights)} | {r['n']} | {r['left_out']} | "
                 f"{r['mean']:+.4f} | [{r['low']:+.4f}, {r['high']:+.4f}] | {r['p']:.2g} | {r['p_holm']:.2g} | "
                 f"{'yes' if r['supported'] else 'no'} |")
    return [*L, ""]


def gains_table(measured: Mapping[str, Mapping[str, float]], predictions: Mapping) -> list[str]:
    predicted = {regime_name(r): r for r in predictions["regimes"]}
    L = ["| regime | " + " | ".join(f"{NAMES[arm]}: measured | predicted" for arm in measured) + " |",
         "|---|" + "---:|---:|" * len(measured)]
    L += [f"| {name} | " + " | ".join(f"{of.get(name, math.nan):+.1%} | {r[f'gain_vs_{arm}']:+.1%}"
                                      for arm, of in measured.items()) + " |" for name, r in predicted.items()]
    return [*L, ""]


def arms_table(rows: Sequence[Mapping]) -> list[str]:
    L = ["| regime | arm | runs | J | cost (USD) | attainment | resizes | reversals |",
         "|---|---|---:|---:|---:|---:|---:|---:|"]
    return [*L, *(f"| {r['setting']} | {NAMES[r['arm']]} | {r['runs']} | {r['J']:.4f} | {r['cost']:.4f} | "
                  f"{r['attainment']:.4f} | {r['resizes']:.1f} | {r['reversals']:.1f} |" for r in rows), ""]


def report(s: Mapping, meta: Mapping, predictions: Mapping) -> str:
    return "\n".join([
        "# The registered campaign on hosted machines (H11): scores", "",
        *(["**DRAFT DESIGN: a pipeline check, not a result.**", ""] if meta["draft"] else []),
        f"Written by `testbed/hvpa_hosted/campaign.py` from the plan with sha256 `{meta['plan_sha256']}` and the "
        f"design with sha256 `{meta['design_sha256']}`. The protocol is `research/registration/PROTOCOL_HOSTED.md`; "
        f"this file only applies it. {s['runs']} of {s['planned']} planned runs are measurements.", "",
        "## Claims", "", "J = cost + 1e-4 x late requests, of one run of an hour. One-sided t tests over the "
        "schedules, a sum running over the regimes of its claim; "
        f"alpha {s['alpha']:g}, Holm's correction over the {len(s['claims'])}.", "",
        *claims_table(s["claims"], len(predictions["regimes"])),
        "## What tells where joint control gains", "", "Holm's correction over the three.", "",
        *account.table(s["account"]["tests"]), "",
        f"{s['account']['without_loss']} decisions had no loss, because their pair did not fit the node.", "",
        "## Readings (no test)", "", "The gain of joint control, in % of the other arm's J, and what the twin "
        "predicted before any live run:", "", *gains_table(s["gains"], predictions),
        "What each arm did, means over its runs:", "", *arms_table(s["arms"])])


# --- Command line -----------------------------------------------------------

def write_plan(args: argparse.Namespace) -> int:
    if args.out.exists():
        raise SystemExit(f"{args.out} exists: a plan is written once")
    design = main_score.load_design(args.design)
    plan = make_plan(design, read(args.predictions), small_draw.load(args.protocol, args.draw))
    args.out.write_text(json.dumps(plan, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(plan['regimes'])} regimes, {design['schedules']} schedules each")
    return 0


def write_score(args: argparse.Namespace) -> int:
    design, predictions = main_score.load_design(args.design, args.allow_draft), read(args.predictions)
    s = score(read(args.plan), args.runs, design, predictions)
    meta = {"draft": bool(design.get("draft")), "plan_sha256": hashlib.sha256(args.plan.read_bytes()).hexdigest(),
            "design_sha256": hashlib.sha256(args.design.read_bytes()).hexdigest()}
    args.out.mkdir(parents=True, exist_ok=True)
    kept = json.dumps(main_score.stats.clean({**meta, **s}), indent=1, allow_nan=False)
    (args.out / "score.json").write_text(kept + "\n", encoding="utf-8", newline="\n")
    text = report(s, meta, predictions)
    (args.out / "SCORE.md").write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p, s = sub.add_parser("plan"), sub.add_parser("score")
    p.add_argument("--protocol", type=Path, default=PROTOCOL)
    p.add_argument("--draw", type=Path, default=DRAW)
    s.add_argument("--plan", type=Path, default=PLAN)
    s.add_argument("--runs", type=Path, required=True)
    s.add_argument("--allow-draft", action="store_true", help="score with a draft design: a pipeline check only")
    for one in (p, s):
        one.add_argument("--design", type=Path, default=DESIGN)
        one.add_argument("--predictions", type=Path, default=PREDICTIONS)
        one.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    return write_plan(args) if args.cmd == "plan" else write_score(args)


if __name__ == "__main__":
    sys.exit(main())
