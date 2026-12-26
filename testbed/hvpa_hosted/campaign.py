"""The registered campaign on hosted machines (programme 2, H11): its plan, and its score.

  plan   main_runs.make_plan, which H8 froze, with the fourth arm: per live regime as many schedules as every contrast
         needs for a power of 0.9 after Holm's correction over all nine, in whole blocks of four_arms.BLOCK; the run
         orders are four_arms.py's and the seeds the registered draw's. Written once, committed before any run.
  score  main_score.score, which H8 froze, with the fourth arm: joint control (A4) against the per-knob planner (A3),
         the autoscaler pair that the VPA's documentation warns against (A1) and the one it advises (A2), in every
         regime; and account.py's two tests on the per-knob planner's own log, with Holm's correction of their own.
         Below them, what each arm did, without a test. Writes score.json and SCORE.md.

    python campaign.py plan --out main_plan.json
    python campaign.py score --runs main_runs --out main_score
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Mapping, Sequence

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for p in (HERE, HERE.parent / "hvpa", REPO / "research" / "hvpa", REPO / "research" / "registration"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import account  # noqa: E402
import four_arms  # noqa: E402
import main_runs  # noqa: E402
import main_score  # noqa: E402
import pilot  # noqa: E402
import small_draw  # noqa: E402

PROTOCOL = REPO / "research" / "registration" / "PROTOCOL_HOSTED.md"
DRAW = PROTOCOL.with_name("HOSTED_DRAW.json")
PREDICTIONS = HERE / "calibration" / "predictions.json"
PILOT_RUNS, PLAN, DESIGN = HERE / "pilot_runs", HERE / "main_plan.json", HERE / "main_design.json"
COMPARATORS = {"A3": "the per-knob planner", "A1": "HPA on CPU with the VPA", "A2": "HPA on the rate with the VPA"}


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def make_plan(pilot_runs: Path, predictions: dict, draw: dict) -> dict:
    with four_arms.changed((pilot, "ARMS", four_arms.ARMS), (pilot, "contrasts", four_arms.contrasts),
                           (main_runs, "BALANCE", four_arms.BLOCK), (main_runs, "main_order", four_arms.order)):
        plan = main_runs.make_plan(pilot_runs, predictions, draw, {})
    return {**plan, "design": "WP17's registered campaign on hosted machines: testbed/hvpa_hosted/campaign.py"}


def score(plan: dict, runs: Path, design: dict, predictions: dict) -> dict:
    with four_arms.changed((main_score, "COMPARATORS", tuple(COMPARATORS))):
        scored = main_score.score(plan, runs, design, predictions)
    rows = account.logged(plan, runs)
    return {**scored, "account": account.tests(rows, float(design["alpha"])),
            "decisions_without_loss": sum(r.without_loss for r in rows), "arms": arms(plan, runs)}


def arms(plan: Mapping, runs: Path) -> list[dict]:
    """What each arm did per regime: means over its valid runs."""
    out = []
    for r in plan["regimes"]:
        for arm in four_arms.ARMS:
            recs = [rec for sc in r["schedules"]
                    if (rec := main_score.record(runs, r["width"], r["sigma"], sc["k"], arm)) is not None]
            values = {"J": [pilot.j_live(x) for x in recs], "cost": [x["watch"]["cost"] for x in recs],
                      "attainment": [x["k6"]["attainment"] for x in recs],
                      "resizes": [x["watch"]["resizes"] for x in recs],
                      "reversals": [x["watch"]["reversals"] for x in recs]}
            out.append({"width": r["width"], "sigma": r["sigma"], "arm": arm, "runs": len(recs),
                        **{name: statistics.fmean(v) if v else math.nan for name, v in values.items()}})
    return out


def contrast_table(contrasts: Sequence[Mapping]) -> list[str]:
    L = ["| regime | joint control against | pairs | left out | its mean J | gain | mean d (95% CI) | p | Holm p | "
         "supported |", "|---|---|---:|---:|---:|---:|---|---:|---:|---|"]
    return L + [f"| w{c['width']} s{c['sigma']} | {COMPARATORS[c['arm']]} | {c['n']} | {c['left_out']} | "
                f"{c['mean_J_arm']:.4f} | {c['gain']:+.1%} | {main_score.stats.intervals(c)} | {c['p']:.2g} | "
                f"{c['p_holm']:.2g} | {'yes' if c['supported'] else 'no'} |" for c in contrasts]


def arm_table(rows: Sequence[Mapping]) -> list[str]:
    names = {"A4": "joint", **{arm: name.removeprefix("the ") for arm, name in COMPARATORS.items()}}
    L = ["| regime | arm | runs | J | cost (USD) | attainment | resizes | reversals |",
         "|---|---|---:|---:|---:|---:|---:|---:|"]
    return L + [f"| w{r['width']} s{r['sigma']} | {names[r['arm']]} | {r['runs']} | {r['J']:.4f} | {r['cost']:.4f} | "
                f"{r['attainment']:.4f} | {r['resizes']:.1f} | {r['reversals']:.1f} |" for r in rows]


def report(s: Mapping, meta: Mapping) -> str:
    rank = s["H8_rank"]
    return "\n".join([
        "# The registered campaign on hosted machines (H11): scores", "",
        *(["**DRAFT DESIGN: a pipeline check, not a result.**", ""] if meta["draft"] else []),
        f"Written by `testbed/hvpa_hosted/campaign.py` from the plan with sha256 `{meta['plan_sha256']}` and the "
        f"design with sha256 `{meta['design_sha256']}`. The protocol is `research/registration/PROTOCOL_HOSTED.md`; "
        "this file only applies it.", "",
        "## Joint control against each comparator", "",
        f"d = J(comparator) - J(joint) on the same schedule, J = cost + 1e-4 x late requests; one-sided paired "
        f"t-tests, alpha {s['alpha']}, Holm's correction over the {len(s['family'])}.", "",
        *contrast_table(s["contrasts"]), "",
        "## The account: where joint control gains", "", *account.table(s["account"]), "",
        f"{s['decisions_without_loss']} decisions had no loss, because their pair did not fit the node.", "",
        f"H8's criterion: over the {rank['regimes']} regimes, Spearman's correlation between the twin's mean index and "
        f"the gain against the per-knob planner is {main_score.f(rank['rho'], '+.2f')} (at least {rank['criterion']}: "
        f"{'met' if rank['met'] else 'not met'}). A criterion, not a test: with three regimes chance alone meets it "
        "once in six.", "",
        "## What each arm did, without a test", "", *arm_table(s["arms"]), ""])


def write_plan(args: argparse.Namespace) -> int:
    if args.out.exists():
        raise SystemExit(f"{args.out} exists: a plan is written once")
    plan = make_plan(args.pilot, read(args.predictions), small_draw.load(args.protocol, args.draw))
    args.out.write_text(json.dumps(plan, indent=1) + "\n", encoding="utf-8", newline="\n")
    for r in plan["regimes"]:
        print(f"w{r['width']} s{r['sigma']}: {r['schedules_n']} schedules")
    return 0


def write_score(args: argparse.Namespace) -> int:
    design = main_score.load_design(args.design, args.allow_draft)
    s = score(read(args.plan), args.runs, design, read(args.predictions))
    meta = {"draft": bool(design.get("draft")), "plan_sha256": hashlib.sha256(args.plan.read_bytes()).hexdigest(),
            "design_sha256": hashlib.sha256(args.design.read_bytes()).hexdigest()}
    args.out.mkdir(parents=True, exist_ok=True)
    kept = json.dumps(main_score.stats.clean({**meta, **s}), indent=1, allow_nan=False)
    (args.out / "score.json").write_text(kept + "\n", encoding="utf-8", newline="\n")
    text = report(s, meta)
    (args.out / "SCORE.md").write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p, s = sub.add_parser("plan"), sub.add_parser("score")
    p.add_argument("--pilot", type=Path, default=PILOT_RUNS)
    p.add_argument("--protocol", type=Path, default=PROTOCOL)
    p.add_argument("--draw", type=Path, default=DRAW)
    s.add_argument("--plan", type=Path, default=PLAN)
    s.add_argument("--runs", type=Path, required=True)
    s.add_argument("--design", type=Path, default=DESIGN)
    s.add_argument("--allow-draft", action="store_true", help="score with a draft design: a pipeline check only")
    for one in (p, s):
        one.add_argument("--predictions", type=Path, default=PREDICTIONS)
        one.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    return write_plan(args) if args.cmd == "plan" else write_score(args)


if __name__ == "__main__":
    sys.exit(main())
