"""The first hosted pilot, read again with both twins (programme 2).

On 27 December 2026 the live design of H8 ran once on GitHub's Arm machines: 18 schedules of an hour, each under the
joint planner (A4), the per-knob planner (A3), the HPA on CPU beside the VPA (A1) and KEDA beside the VPA (A2)
(testbed/hvpa_hosted, plan pilot_plan.json, records pilot_runs/). It decided nothing: it was there to show whether the
machinery and the twin can be trusted. Neither could, and H11 is built on what it taught. This program puts its 72 runs
beside the twin that forgets (research/hvpa/twin.py, H8's own) and beside the one that holds every request
(queue_twin.py), which was written afterwards. So the second comparison is a look back, not a prediction.

GitHub had given two kinds of processor, and the calibration was of one. Both twins serve each run on the calibration
of its own machine's kind, while the live arms went by the one that they had been given. `J_one` is the twin that holds
every request with that one calibration for every machine.

    python first_pilot.py --out FIRST_PILOT.md
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Sequence

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
HOSTED = HERE.parent / "hvpa_hosted"
for p in (HERE, HOSTED):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import campaign  # noqa: E402
import pilot_report  # noqa: E402
import queue_twin as qt  # noqa: E402

RUNS = HOSTED / "pilot_runs"
GIVEN = pilot_report.CALIBRATION     # what the live arms went by: a Neoverse-V3
KINDS = {"Neoverse-V3": GIVEN, "Neoverse-N2": HERE / "calibration" / "calibration.json"}
NAMES = {"A4": "joint", "A3": "per-knob", "A1": "HPA on CPU + VPA", "A2": "KEDA + VPA"}
PLANNER_CPU = 0.25                   # of the node, free while no planner ran (defect 2)
DRAWS = 5
KEYS = ["setting", "schedule", "arm"]
DEFECTS = """\
1. A planner that had been deleted lived on for up to 30 s and moved the service that the next arm had just been
   given. H11 waits until its pod is gone, and the pod ends when it is told to.
2. The autoscalers had a quarter of a core more on the node than the planners, whose pod asks for that much. In H11
   every arm without a planner keeps an idle pod of the same size.
3. Pods that the node had refused stay on the API's list as dead. The cost counted them. H11 counts what lives, and
   the cores that the kubelet has given it.
4. The pods' history was not kept, only its sums. H11 keeps every reading, and Prometheus' series.
5. A controller read a rate over 30 s that began before the load did. In H11 every controller has its first say 30 s
   after the load was first seen.
6. GitHub gives two kinds of Arm processor under one name. Their hashing differs by 5%, so the check of the machine's
   speed let both pass, and the calibration was of the rarer kind. H11 runs on the other kind only, on its own
   calibration, and hands a machine of the wrong kind back."""


class H8Planner(qt.Planner):
    """H8's planner (it forgets, no headroom), from where and when the live one first decided."""

    def __init__(self, way: str, width: int, began: tuple[int, float], first_s: float) -> None:
        super().__init__(way, False, width, 1.0, qt.lattice.KAPPA)
        self.began, self.first_s = began, first_s

    def start(self, cl: qt.twin.Cluster) -> None:
        cl.start(*self.began)

    def act(self, cl: qt.twin.Cluster, view: qt.View, plant: qt.service_plant.Plant) -> None:
        with qt.changed((qt, "FIRST_S", self.first_s)):
            super().act(cl, view, plant)


class H8Pair(qt.Fixed):
    """H8's autoscaler pair, twin.HpaVpa."""

    def __init__(self, pair: qt.twin.HpaVpa) -> None:
        self.pair = pair

    def start(self, cl: qt.twin.Cluster) -> None:
        self.pair.start(cl)

    def act(self, cl: qt.twin.Cluster, view: qt.View, plant: qt.service_plant.Plant) -> None:
        self.pair.act(cl, view.now, view.rate, view.usage, plant)


class Believes:
    """An arm that goes by the calibration it was given, whatever the machine is. Every twin's arm takes the plant as
    the last thing it is told."""

    def __init__(self, arm: object, plant: qt.service_plant.Plant) -> None:
        self.arm, self.plant, self.name = arm, plant, getattr(arm, "name", None)      # H8's twin reads it

    def start(self, cl: qt.twin.Cluster) -> None:
        self.arm.start(cl)

    def act(self, *told: object) -> None:
        self.arm.act(*told[:-1], self.plant)


def jobs() -> list[pilot_report.Job]:
    return pilot_report.jobs_of(campaign.read(pilot_report.PLAN))


def kept(job: pilot_report.Job, name: str) -> dict:
    folder = campaign.regime_name(job._asdict()).replace(" ", "_")
    return json.loads((RUNS / folder / f"schedule{job.k}" / f"{name}.json").read_text(encoding="utf-8"))


def record(job: pilot_report.Job) -> dict:
    return kept(job, job.arm)


def kind(job: pilot_report.Job) -> str:
    return kept(job, "machine")["processor"]["Model name"]


def key(job: pilot_report.Job) -> dict:
    return {"setting": campaign.regime_name(job._asdict()), "schedule": job.k, "arm": job.arm}


def live_runs() -> pd.DataFrame:
    rows = []
    for job in jobs():
        rec = record(job)
        late = rec["k6"]["requests"] * (1.0 - rec["k6"]["attainment"])
        rows.append({**key(job), "J": rec["watch"]["cost"] + qt.lattice.KAPPA * late, "cost": rec["watch"]["cost"],
                     "attainment": rec["k6"]["attainment"], "kind": kind(job)})
    return pd.DataFrame(rows)


def arms(job: pilot_report.Job, given: qt.service_plant.Plant, tuned: dict) -> tuple[object, object, float]:
    """(the arm in the twin that holds every request, the arm in H8's, cores of the node free beside it)."""
    h8, again = (pilot_report.controller(job, given, tuned) for _ in range(2))
    if job.arm not in ("A3", "A4"):
        return Believes(H8Pair(again), given), Believes(h8, given), given.node_cpu + PLANNER_CPU
    rec = record(job)
    first = rec["decisions"][0]
    at = 10.0 * round((first["t"] - rec["start_unix"] - 4.0) / 10.0)             # k6 began about 4 s after its Job
    here = H8Planner("joint" if job.arm == "A4" else "apart", job.width, (first["replicas"], first["cpu"]), at)
    return Believes(here, given), Believes(h8, given), given.node_cpu


def expected(job: pilot_report.Job, draws: int = DRAWS) -> dict:
    tuned = campaign.read(campaign.PREDICTIONS)["tuned_targets"]
    given = qt.service_plant.from_calibration(GIVEN)
    own = dataclasses.replace(qt.service_plant.from_calibration(KINDS[kind(job)]), slo_s=given.slo_s)
    rates = np.array(pilot_report.live.schedule(job.shape, job.sigma, job.seed, given.slo_s, given)["rates"])

    def holds(plant: qt.service_plant.Plant) -> dict:
        found = []
        for seed in range(draws):
            arm, _, node = arms(job, given, tuned)
            found.append(qt.run(arm, dataclasses.replace(plant, node_cpu=node), rates, seed))
        return {m: statistics.fmean(f[m] for f in found) for m in ("J", "attainment")}
    _, h8, node = arms(job, given, tuned)
    forgot = qt.twin.run(h8, dataclasses.replace(own, node_cpu=node), rates)
    return {**key(job), **{f"{m}_holds": x for m, x in holds(own).items()}, "J_one": holds(given)["J"],
            **{f"{m}_forgets": forgot[m] for m in ("J", "attainment")}}


def agreement(both: pd.DataFrame) -> list[str]:
    out = ["| arm | runs | J, live | forgets | holds | attainment, live | forgets | holds | Spearman of J, forgets | "
           "holds | typical error of J, forgets | holds |", "|---|" + "---:|" * 11]
    for arm, g in [("all", both), *both.groupby("arm", sort=False)]:
        means = [f"{g[c].mean():.3f}" for m in ("J", "attainment") for c in (m, f"{m}_forgets", f"{m}_holds")]
        ranks = [f"{stats.spearmanr(g[c], g['J']).statistic:+.2f}" for c in ("J_forgets", "J_holds")]
        errors = [f"{100 * np.expm1(np.log(g[c] / g['J']).abs().median()):.0f}%" for c in ("J_forgets", "J_holds")]
        out.append(f"| {NAMES.get(arm, arm)} | {len(g)} | " + " | ".join([*means, *ranks, *errors]) + " |")
    return out


def ratio_rows(both: pd.DataFrame) -> list[str]:
    wide = both.pivot(index=["setting", "schedule"], columns="arm", values=["J", "J_forgets", "J_holds"])
    out = ["| J of | live | forgets | holds | same sign as live, forgets | holds | Spearman over the schedules, "
           "forgets | holds |", "|---|" + "---:|" * 7]
    for arm in (a for a in NAMES if a != "A4"):
        d = {c: np.log(wide[c][arm] / wide[c]["A4"]) for c in ("J", "J_forgets", "J_holds")}
        means = [f"x {np.exp(x.mean()):.2f}" for x in d.values()]
        signs = [f"{int((np.sign(d[c]) == np.sign(d['J'])).sum())} of {len(wide)}" for c in ("J_forgets", "J_holds")]
        ranks = [f"{stats.spearmanr(d[c], d['J']).statistic:+.2f}" for c in ("J_forgets", "J_holds")]
        out.append(f"| {NAMES[arm]} against joint | " + " | ".join([*means, *signs, *ranks]) + " |")
    return out


def one_for_all(both: pd.DataFrame) -> str:
    """What the wrong calibration cost the twin."""
    machines = both.drop_duplicates(["setting", "schedule"])["kind"].value_counts()
    size = {c: 100 * np.expm1(np.log(both[c] / both["J"]).abs().median()) for c in ("J_holds", "J_one")}
    return (f"{machines['Neoverse-N2']} of the {machines.sum()} machines were of the kind that had not been "
            f"calibrated. With the calibration of the other kind for all, the typical error of the twin that holds "
            f"every request is {size['J_one']:.0f}%, not {size['J_holds']:.0f}%.")


def report(both: pd.DataFrame) -> str:
    return "\n".join([
        "# The first hosted pilot, read again", "",
        f"Generated by `testbed/h11/first_pilot.py` from the {len(both)} runs in `testbed/hvpa_hosted/pilot_runs/` (27 "
        "December 2026): 18 schedules of an hour, two in each of H8's nine regimes, each under four arms on one "
        "machine. J = the cost of the cores + 1e-4 USD per late request, H8's prices. The twin that forgets is H8's. "
        "The twin that holds every request was written after the pilot, so its column is a look back, not a "
        "prediction. It takes a planner's first allocation and first moment from the live run. Both twins serve a run "
        "on the calibration of its machine's kind (defect 6).", "",
        "## Every run beside both twins", "", *agreement(both), "", one_for_all(both), "",
        "## The arms against each other", "", "Geometric means over the schedules.", "", *ratio_rows(both), "",
        "## What was wrong with the machinery", "", DEFECTS, ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    with ProcessPoolExecutor() as pool:
        said = pd.DataFrame(pool.map(expected, jobs(), chunksize=2))
    text = report(live_runs().merge(said, on=KEYS, validate="one_to_one"))
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
