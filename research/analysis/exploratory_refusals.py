"""Why separate search refuses more -> eval/results/metrics_exploratory_refusals.csv.gz.

Section 15 finds one controller for which joint search is worth more once refused
requests hardly load the replicas: LEVEL's, whose switching penalty lets replicas go.
Its decoupled version then refuses about twice as many requests. This script runs LEVEL's
planners again on its four sets of runs with synthetic demand, LEVEL2's on its main and its
monotone matrix, and JOINTNESS's on its own, on the AI design points and the registered
seeds, and looks at every refusal: on the registered plant (`full`), and with a twentieth of
a refused request's work on the replicas (`light`, the `refused` part of
exploratory_reruns.py). For each tenant a finished plan refuses, three searches are asked
what they would do from the same state, with the same forecast and the other tenants as
planned: a joint one, the tier alone and the replicas alone. The questions change no
decision.

Four sets of runs that no campaign made go with them:

    other ways    LEVEL's controller, deciding in other ways. Separate search answers the
                  state before the step with every knob at once, and stays put if the
                  answers together score worse than staying. `no_veto` carries them out
                  even so. `tier_first` and `replicas_first` go round the knobs once, each
                  seeing what the ones before it have just decided; `knobwise` goes round
                  until none moves. None of them ever weighs a move of two knobs.
    always        the other planners' separate searches without that comparison, so that
                  what it does to the campaigns' decoupled arms is known.
    between       LEVEL's two searches on the main matrix with three quarters, a half, a
                  quarter and a tenth of the work.
    keepers       the same two searches with light refusals and another switching penalty.
                  LEVEL's and LEVEL2's controllers differ in that penalty alone. In units of
                  what a replica costs per interval it is 0.5 and 3.75; these runs add 1, 1.5
                  and 2.5, and 3.75 on LEVEL's own demand. A step may drop two replicas, so the
                  explanation of section 19 says the difference has to go between 1.5 and 2.5.

EXPLORATORY: no protocol, no test, no verdict. Section 19 of EXPLORATORY_RERUNS.md is built
from the committed CSV by analysis_exploratory_refusals.py.

    python exploratory_refusals.py                 # about 2 h on 7 processes (13,320 runs)
    python exploratory_refusals.py --missing       # only the runs the CSV does not hold yet
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, replace
from itertools import groupby
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from exploratory_reruns import EVAL, REFUSED_WORK, JCACController, model, simulate, write_csv  # noqa: E402
from controller import SWITCH_PENALTY_HALF_REPLICA  # noqa: E402, I001 -- found once exploratory_reruns is
from harness import config as hconfig  # noqa: E402
from harness import sim_backend  # noqa: E402
from harness.systems import SYSTEMS, SystemSpec  # noqa: E402

CSV = EVAL / "results" / "metrics_exploratory_refusals.csv.gz"
PUBLISHED = ("jcac_converged", "jcac_decoupled")
CORRECTED, RATCHET = ("jcac_level", "jcac_level_decoupled"), ("jcac_level_ratchet", "jcac_level_ratchet_decoupled")
PLANNERS = (PUBLISHED, CORRECTED, RATCHET)
ARMS = {"matrix_jointness": PUBLISHED, "matrix_level": CORRECTED, "matrix_level_mono": CORRECTED,
        "matrix_level_lag": CORRECTED, "matrix_level_heldout": CORRECTED,
        "matrix_level2": RATCHET, "matrix_level2_mono": RATCHET}
WAYS = ("no_veto", "tier_first", "replicas_first", "knobwise")
NO_VETO, TIER_FIRST, REPLICAS_FIRST, KNOBWISE = OTHER_WAYS = tuple(f"{CORRECTED[0]}_{way}" for way in WAYS)
ALWAYS = {pair: f"{pair[0]}_no_veto" for pair in PLANNERS}     # planner -> its separate search without the veto
OTHER_WAYS_ON, BETWEEN_ON = tuple(e for e, pair in ARMS.items() if pair == CORRECTED), "matrix_level"
PLANTS, BETWEEN = ("full", "light"), ("three_quarters", "half", "quarter", "tenth")
WORK = {"full": 1.0, "three_quarters": 0.75, "half": 0.5, "quarter": 0.25, "tenth": 0.1,
        "light": dict(REFUSED_WORK)["wu_tier_none"]}
REPLICA_STEP = 2 * SWITCH_PENALTY_HALF_REPLICA                 # what a replica costs per interval, in the objective
KEEPERS = {steps: tuple(f"{arm}_penalty_{steps:g}" for arm in CORRECTED) for steps in (1.0, 1.5, 2.5, 3.75)}
PENALTY = {keeper: (arm, steps) for steps, pair in KEEPERS.items() for keeper, arm in zip(pair, CORRECTED, strict=True)}
CELL_KEYS = ("workload", "tenant_mix", "cluster_size", "rep")
METRICS = ("total_cost_usd", "mean_violation", "mean_jain", "mean_excess", "tier_none_step_share",
           "shed_request_share", "cost_per_served_request", "steps")


@dataclass(frozen=True)
class Job:
    plant: str
    run: hconfig.RunSpec


@dataclass(frozen=True)
class Refusal:
    """One tenant a plan refuses, and what other searches would do from the same state."""
    begins: bool            # it was served until this plan
    joint_serves: bool
    joint_adds: bool        # ... and adds replicas in the same move
    tier_serves: bool       # the tier alone, with replicas and cache held
    replicas_wanted: int    # the change the replicas alone would make, with tier and cache held


class OneRound(JCACController):
    """Knob-wise search that goes round once: replicas, then cache, then tier."""
    MAX_KNOB_ROUNDS = 1


class TierFirst(OneRound):
    """The same round the other way: tier, then cache, then replicas."""
    def _knob_candidates(self, tid: str, base: model.TenantState, held: model.TenantState,
                         knob: str) -> list[model.TenantState]:
        swapped = {"replicas": "tier", "tier": "replicas"}.get(knob, knob)
        return super()._knob_candidates(tid, base, held, swapped)


class NoVeto(JCACController):
    """Separate search whose answers are carried out together even where staying put scores
    better. The planner compares the two only while `converge_sweeps` is on."""
    def _best_for_tenant_decoupled(self, *args, **kwargs) -> model.TenantState:
        self.converge_sweeps = False
        try:
            return super()._best_for_tenant_decoupled(*args, **kwargs)
        finally:
            self.converge_sweeps = True


CONTROLLERS = {**dict.fromkeys(ALWAYS.values(), NoVeto), TIER_FIRST: TierFirst, REPLICAS_FIRST: OneRound}


def other_way(arm: str) -> SystemSpec:
    """A campaign's controller with another search, or LEVEL's with another switching penalty."""
    if arm in PENALTY:
        base, steps = PENALTY[arm]
        return SystemSpec("jcac", params={**SYSTEMS[base].params, "switch_penalty": steps * REPLICA_STEP},
                          description=f"{base}, switching penalty {steps:g} replica-steps (exploratory_refusals.py)")
    joint, way = next((pair[0], way) for pair in PLANNERS for way in WAYS if arm == f"{pair[0]}_{way}")
    search = "decoupled" if way == "no_veto" else "knobwise"
    return SystemSpec("jcac", params={**SYSTEMS[joint].params, "knob_search": search},
                      description=f"{joint}, {way} (exploratory_refusals.py)")


def on_plant(run: hconfig.RunSpec, plant: str) -> hconfig.RunSpec:
    refused = () if plant == "full" else (("wu_tier_none", WORK[plant]),)
    return replace(run, store_timeseries=True, model_form=tuple(sorted((*run.model_form, *refused))))


def jobs() -> list[Job]:
    out = []
    for experiment, systems in ARMS.items():
        spec = hconfig.load(EVAL / "experiments" / f"{experiment}.yaml")
        runs = [r for r in hconfig.expand(spec) if r.system in systems and "crud" not in r.workload]
        if experiment == BETWEEN_ON:
            out += [Job(plant, on_plant(r, plant)) for plant in BETWEEN for r in runs]
            out += [Job("light", on_plant(replace(r, system=keeper), "light"))
                    for keeper, (arm, _) in PENALTY.items() for r in runs if r.system == arm]
        ways = OTHER_WAYS if experiment in OTHER_WAYS_ON else (ALWAYS[systems],)
        runs += [replace(r, system=way) for way in ways for r in runs if r.system == systems[0]]
        out += [Job(plant, on_plant(r, plant)) for plant in PLANTS for r in runs]
    return out


def missing(wanted: list[Job], done: pd.DataFrame) -> list[Job]:
    """The jobs that have no row yet."""
    held = set(done[["experiment", "plant", "system", *CELL_KEYS]].itertuples(index=False, name=None))
    return [job for job in wanted
            if (job.run.experiment, job.plant, job.run.system, *(getattr(job.run, k) for k in CELL_KEYS)) not in held]


def knob_alone(controller: JCACController, tid: str, knob: str) -> model.TenantState:
    """The best value of one knob with the other two held, as separate search scores it."""
    chosen, horizons, origin, cost_horizons = controller._last_plan_ctx
    base, config = origin[tid], controller.configs[tid]
    held = controller._admitted_anchor(tid, base)
    others = controller._others(tid, chosen, horizons, cost_horizons)
    budget = config.hourly_budget_usd * model.CONTROL_INTERVAL_S / 3600.0
    scored = ((controller._candidate_score(tid, c, base, others, horizons, cost_horizons, budget), c)
              for c in JCACController._knob_candidates(controller, tid, base, held, knob))
    feasible = [(score, c) for score, c in scored if score is not None]
    return min(feasible, key=lambda pair: pair[0])[1] if feasible else held


def look_at_refusals(controller: JCACController) -> dict[str, Refusal]:
    """Every tenant that the plan just made refuses."""
    chosen, horizons, origin, cost_horizons = controller._last_plan_ctx
    out = {}
    for tid in (t for t, state in chosen.items() if state.tier == "none"):
        before = origin[tid]
        best = controller._best_for_tenant(tid, chosen, horizons, origin, cost_horizons)
        serves = best.tier != "none"
        out[tid] = Refusal(before.tier != "none", serves, serves and best.replicas > before.replicas,
                           knob_alone(controller, tid, "tier").tier != "none",
                           knob_alone(controller, tid, "replicas").replicas - before.replicas)
    return out


def causes(refused: list[Refusal]) -> dict[str, int]:
    """Refused tenant-steps by cause. The first four cover them all: a joint search would
    refuse too; or it would serve, and the refusal begins here, or goes on although the tier
    alone would serve, or goes on because neither knob alone would end it."""
    missed = [r for r in refused if r.joint_serves]
    begun = [r for r in missed if r.begins]
    clash = [r for r in missed if not r.begins and r.tier_serves]
    return {"joint_refuses_too": len(refused) - len(missed), "begun": len(begun), "clash": len(clash),
            "no_knob_alone": len(missed) - len(begun) - len(clash),
            "begun_adding_replicas": sum(r.replicas_wanted > 0 for r in begun),
            "clash_dropping_replicas": sum(r.replicas_wanted < 0 for r in clash),
            "joint_adds_replicas": sum(r.joint_adds for r in missed)}


@contextmanager
def _installed(arm: str, log: list[dict]) -> Iterator[None]:
    """For one run: the arm in the registry if it is one of the other ways, and a controller
    that looks at its own refusals. A pooled worker runs many jobs: both are undone."""
    class Recorder(CONTROLLERS.get(arm, JCACController)):
        def plan(self, *args, **kwargs):
            plans = super().plan(*args, **kwargs)
            log.append(look_at_refusals(self))
            return plans

    published, registered = simulate.JCACController, arm in SYSTEMS
    simulate.JCACController = Recorder
    if not registered:
        SYSTEMS[arm] = other_way(arm)
    try:
        yield
    finally:
        simulate.JCACController = published
        if not registered:
            del SYSTEMS[arm]


def refusals(rows: list[dict]) -> dict[str, int]:
    """Refused tenant-steps, the unbroken runs they form, and the replicas a tenant holds."""
    by_tenant: dict[str, list[dict]] = {}
    for row in sorted(rows, key=lambda r: r["step"]):
        by_tenant.setdefault(row["tenant"], []).append(row)
    refusing = [r for r in rows if r["tier"] == "none"]
    unbroken = sum(refused for steps in by_tenant.values()
                   for refused, _ in groupby(steps, lambda r: r["tier"] == "none"))
    return {"tenant_steps": len(rows), "refused_steps": len(refusing), "refusals": unbroken,
            "replicas_refusing": sum(r["replicas"] for r in refusing),
            "replicas_serving": sum(r["replicas"] for r in rows if r["tier"] != "none")}


def measure(job: Job) -> dict:
    """One run as one CSV row."""
    run, log = job.run, []
    with _installed(run.system, log):
        result = sim_backend.execute(run)
    rows, metrics = result["timeseries"], result["metrics"]
    refused = [log[row["step"] - 1][row["tenant"]] for row in rows if row["tier"] == "none"]
    return {"experiment": run.experiment, "plant": job.plant, "system": run.system,
            **{key: getattr(run, key) for key in CELL_KEYS}, "seed": run.seed,
            **{name: metrics[name] for name in METRICS}, **refusals(rows), **causes(refused)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--processes", type=int, default=7)
    ap.add_argument("--missing", action="store_true", help="keep the CSV's rows and run only the jobs it lacks")
    args = ap.parse_args()
    started, wanted, kept = time.time(), jobs(), []
    if args.missing:
        kept = [pd.read_csv(CSV, float_precision="round_trip")]
        wanted = missing(wanted, kept[0])
    with ProcessPoolExecutor(args.processes) as pool:
        fresh = pd.DataFrame(list(pool.map(measure, wanted, chunksize=4)))
    rows = pd.concat([*kept, fresh], ignore_index=True)
    write_csv(rows.sort_values(["experiment", "plant", "system", *CELL_KEYS], ignore_index=True), CSV)
    print(f"{len(fresh):,} runs in {(time.time() - started) / 60:.1f} min, {len(rows):,} rows", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
