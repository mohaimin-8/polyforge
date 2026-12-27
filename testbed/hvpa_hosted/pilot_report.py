"""What the hosted pilot showed, and how surely the registered campaign can answer (programme 2, H11).

The pilot ran two schedules in each of the twin's nine regimes, every schedule once under each of the four arms, back
to back on one machine. This reads its records and writes PILOT.md. Nothing in it is a test of H11: the campaign draws
schedules of its own.

  the runs      what every arm cost in every regime, and joint control's gain beside the twin's prediction
  the twin      run again on every schedule's own demand: does it know what a live run costs?
  the account   account.py's two tests, on these schedules
  the power     of every claim of main_design.json: the share of made-up campaigns in which it is supported. A made-up
                campaign is the twin on new demands plus the pilot's difference between live and twin: that
                difference's mean per regime and arm, times a share of 1, 0.5 or 0, and the scatter of whole
                schedules around it

    python pilot_report.py --runs pilot_runs --out PILOT.md
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from typing import Mapping, NamedTuple, Sequence

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import account  # noqa: E402
import campaign  # noqa: E402
import four_arms  # noqa: E402
import live  # noqa: E402
import main_score  # noqa: E402
import service_plant  # noqa: E402
import twin  # noqa: E402
import workloads  # noqa: E402

CALIBRATION, PLAN = HERE / "calibration" / "calibration.json", HERE / "pilot_plan.json"
FIRST_SEED = 100_000            # of the made-up campaigns' demands; the pilot's seeds are 0 to 17
CAMPAIGNS, SEED = 300, 20261228
SHARES = (1.0, 0.5, 0.0)
MEASURES = ("J", "cost", "attainment")
KEYS = ["setting", "workload", "arm"]


class Job(NamedTuple):
    """One run for the twin."""
    width: int
    sigma: float
    k: int
    shape: str
    seed: int
    arm: str


def controller(job: Job, plant: service_plant.Plant, tuned: Mapping) -> twin.Planner | twin.HpaVpa:
    """The twin's edition of a live arm, the autoscaler pairs at the targets they had live."""
    if job.arm in ("A3", "A4"):
        return twin.Planner(job.arm == "A4", job.width)
    metric = {"A1": "cpu", "A2": "rate"}[job.arm]
    return twin.HpaVpa(metric, plant, "default", target=tuned[str(job.sigma)][f"{metric}_default"])


def twin_run(job: Job, tuned: Mapping) -> dict:
    plant = service_plant.from_calibration(CALIBRATION)
    rates = np.array(live.schedule(job.shape, job.sigma, job.seed, plant.slo_s, plant)["rates"])
    found = twin.run(controller(job, plant, tuned), plant, rates)
    return {"setting": campaign.regime_name(job._asdict()), "workload": job.k, "arm": job.arm,
            **{m: found[m] for m in MEASURES}}


def twin_table(jobs: Sequence[Job], predictions: Mapping, workers: int) -> pd.DataFrame:
    run = partial(twin_run, tuned=predictions["tuned_targets"])
    if workers == 1:
        return pd.DataFrame(map(run, jobs))
    with ProcessPoolExecutor(workers) as pool:
        return pd.DataFrame(pool.map(run, jobs, chunksize=4))


def jobs_of(plan: Mapping) -> list[Job]:
    return [Job(r["width"], r["sigma"], s["k"], s["shape"], s["seed"], arm) for r in plan["regimes"]
            for s in r["schedules"] for arm in four_arms.ARMS]


def new_demands(predictions: Mapping, schedules: int) -> list[Job]:
    """As many schedules per regime as the campaign will have, in its balance of shapes, with seeds of their own."""
    shapes = workloads.all_shapes()
    return [Job(r["width"], r["sigma"], k, shapes[(k + place) % len(shapes)], FIRST_SEED + place * schedules + k, arm)
            for place, r in enumerate(predictions["regimes"]) for k in range(schedules) for arm in four_arms.ARMS]


# --- The power --------------------------------------------------------------

def differences(measured: pd.DataFrame, simulated: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    """Live J minus the twin's: its mean per regime and arm, and every whole schedule's scatter around that mean, one
    row per schedule. A regime has n schedules, so the scatter is stretched by sqrt(n / (n - 1))."""
    both = measured.set_index(KEYS).J - simulated.set_index(KEYS).J
    wide = both.unstack("arm")[list(four_arms.ARMS)].dropna()
    by = wide.groupby(level="setting", sort=False)
    n = by[four_arms.ARMS[0]].transform("size")
    scatter = (wide - by.transform("mean")).mul(np.sqrt(n / (n - 1).clip(lower=1)), axis=0)
    return by.mean(), scatter[n > 1].to_numpy()


def power(design: Mapping, simulated: pd.DataFrame, mean: pd.DataFrame, scatter: np.ndarray, share: float,
          campaigns: int = CAMPAIGNS) -> dict[str, float]:
    """Per claim, the share of the made-up campaigns in which campaign.py's own scorer supports it."""
    wide = simulated.set_index(KEYS).J.unstack("arm")[list(four_arms.ARMS)]
    shift = share * mean.reindex(wide.index.get_level_values("setting")).to_numpy()
    rng, held = np.random.default_rng([SEED, round(100 * share)]), dict.fromkeys(design["tests"], 0)
    tests = {name: campaign.in_h9s_terms(test) for name, test in design["tests"].items()}
    for _ in range(campaigns):
        made = wide + shift + scatter[rng.integers(len(scatter), size=len(wide))]
        table = made.stack().rename("J").reset_index()
        for name, r in campaign.h9.score(table, {"alpha": design["alpha"], "tests": tests}).items():
            held[name] += r["supported"]
    return {name: n / campaigns for name, n in held.items()}


# --- The report -------------------------------------------------------------

def agreement_lines(measured: pd.DataFrame, simulated: pd.DataFrame) -> list[str]:
    both = measured.merge(simulated, on=KEYS, suffixes=("", "_twin")).dropna()
    L = ["| arm | runs | J, live | J, twin | cost, live | cost, twin | attainment, live | attainment, twin | "
         "rank correlation of J |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for arm, own in both.groupby("arm", sort=False):
        means = " | ".join(f"{own[m].mean():.4f} | {own[f'{m}_twin'].mean():.4f}" for m in MEASURES)
        L.append(f"| {campaign.NAMES[arm]} | {len(own)} | {means} | {own.J.corr(own.J_twin, method='spearman'):+.2f} |")
    wide = both.pivot(index=["setting", "workload"], columns="arm", values=["J", "J_twin"]).dropna()
    out = []
    for arm in (a for a in campaign.NAMES if a != "A4"):
        gained, expected = (wide[m][arm] - wide[m]["A4"] for m in ("J", "J_twin"))
        out.append(f"- against {campaign.NAMES[arm]}: rank correlation over the {len(wide)} schedules "
                   f"{gained.corr(expected, method='spearman'):+.2f}, the same sign in "
                   f"{int((np.sign(gained) == np.sign(expected)).sum())}, mean live {gained.mean():+.4f}, mean twin "
                   f"{expected.mean():+.4f}")
    return [*L, "", "Joint control's gain in J per schedule, live and in the twin on the same demand:", "", *out, ""]


def power_lines(design: Mapping, found: Mapping[float, Mapping[str, float]]) -> list[str]:
    if not design["tests"]:
        return ["The design has no claims yet.", ""]
    heads = {1.0: "live as in the pilot", 0.5: "half way", 0.0: "live as the twin"}
    L = ["| claim | regimes | " + " | ".join(heads[s] for s in found) + " |", "|---|---|" + "---:|" * len(found)]
    L += [f"| **{name}**: {test['claim']} | {len(test['regimes'])} | "
          + " | ".join(f"{of[name]:.0%}" for of in found.values()) + " |" for name, test in design["tests"].items()]
    return [*L, ""]


def report(plan: Mapping, runs: Path, design: Mapping, predictions: Mapping, workers: int) -> str:
    measured, simulated = campaign.runs_table(plan, runs), twin_table(jobs_of(plan), predictions, workers)
    gains = {arm: campaign.measured_gains(measured, arm) for arm in campaign.NAMES if arm != "A4"}
    arms = measured.groupby(["setting", "arm"], sort=False)
    means = arms[list(campaign.READINGS)].mean().assign(runs=arms["J"].count()).reset_index()
    rows = account.logged(plan, runs)
    found: dict[float, dict[str, float]] = {}
    if design["tests"]:
        fresh = twin_table(new_demands(predictions, design["schedules"]), predictions, workers)
        mean, scatter = differences(measured, simulated)
        found = {share: power(design, fresh, mean, scatter, share) for share in SHARES}
    return "\n".join([
        "# The pilot on hosted machines (H11)", "",
        "Generated by `testbed/hvpa_hosted/pilot_report.py` from `pilot_plan.json` and the runs' records. "
        f"{int(measured.J.count())} of {len(measured)} planned runs are measurements. Two schedules per regime decide "
        "nothing: the pilot serves the design of the campaign.", "",
        "## Joint control's gain", "", "In % of the other arm's J, measured and predicted by the twin before any "
        "live run.", "", *campaign.gains_table(gains, predictions),
        "## What each arm did", "", *campaign.arms_table(means.to_dict("records")),
        "## The twin on the same demands", "", *agreement_lines(measured, simulated),
        "## The account, on the pilot", "", *account.table(account.tests(rows, float(design["alpha"]))), "",
        "## The power of the campaign's claims", "", f"{design['schedules']} schedules per regime, "
        f"{CAMPAIGNS} made-up campaigns per column.", "", *power_lines(design, found)])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--runs", type=Path, required=True)
    ap.add_argument("--plan", type=Path, default=PLAN)
    ap.add_argument("--design", type=Path, default=campaign.DESIGN)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    design = main_score.load_design(args.design, allow_draft=True)
    text = report(campaign.read(args.plan), args.runs, design, campaign.read(campaign.PREDICTIONS), args.workers)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
