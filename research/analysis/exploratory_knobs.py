"""What programme 2's tuned controllers do with their knobs -> eval/results/metrics_exploratory_knobs.csv.gz.

WP9 (research/comparators) tuned five controllers on 120 workloads and compared them on 120
others. Joint and per-knob search tied in five of its six campaigns. The campaigns kept each
run's scores, not its settings, so they cannot say whether the two searches agreed on what to
do or had nothing to do. This script asks that, in two parts.

    campaigns     every held-out run of the six campaigns again, each arm at the configuration
                  its campaign chose, with its replicas, cache and tier counted. J must come
                  back equal. The joint planner's decisions also go through the interaction
                  index (research/theory), which no campaign computed.
    with work     the five arms again where the knobs have work, in the campaigns' own demand.
                  The campaigns' plant B counts a request as 48 tokens of a 0.5B model, and
                  nothing prices the quality of an answer. Here a request takes `load` times the
                  work, or J and the planners charge `quality` for each unit of lost answer
                  quality, or both; and the planners' steps are the campaigns' (two replicas) or
                  wide ones (eight replicas and any cache size). Every arm is tuned anew in every
                  condition: 16 configurations, the first of WP9's own draws, on 24 tuning
                  workloads, 12 of each class. Selection, objective and held-out workloads are
                  WP9's. A sweep takes `load` through 2, 4, 8 and 32 with the three searches. The
                  settings with load, and with load and quality, run once more with WP9's whole
                  tuning budget: 64 configurations on all 120 tuning workloads.

Two further passes read what those runs mean:

    --references  WP1's clairvoyant lines for the settings without a price on quality (they need
                  that), computed as WP9 has them: the lower bound LB2 and the best fixed plan.
    --refusals    the planners' held-out runs with work once more. For every decision that refuses
                  a tenant's requests: would a joint search have served them, from the same state
                  and with the same weights, forecast and step? If so, searching the knobs apart
                  keeps the tenant out. How long the tenant stays out after such a missed chance is
                  counted too, and how many replicas it is left with.

Written before the second part ran: if the paper's account is right (joint control pays where
steps are wide and capacity is shared), the gain of joint search stays below 2% of J at
two-replica steps, also when the knobs have work, and is larger at eight-replica steps where
load and quality are both on, because the tier and the replicas then share the most. The sweep
was added after that was written and before any run with load had been seen; the expectation does
not speak of it. The two runs with the whole tuning budget were added after the others had been seen:
the first question they raise is whether 16 configurations were enough for the arms that lost.

EXPLORATORY: no protocol, no test, no verdict. Section 20 of EXPLORATORY_RERUNS.md is built from
the committed CSV by analysis_exploratory_knobs.py.

    python exploratory_knobs.py                       # both parts, on 7 processes: about 15 h, 10 of them
                                                      # for the settings with the whole tuning budget
    python exploratory_knobs.py --only "B own" "B load"
    python exploratory_knobs.py --references          # about 15 min
    python exploratory_knobs.py --refusals            # about 30 min
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
import time
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parent
sys.path[:0] = [str(HERE), *(str(RESEARCH / d) for d in ("comparators", "theory", "control2", "plant2"))]
from exploratory_reruns import EVAL, write_csv  # noqa: E402  (puts the harness on the path)
import arms  # noqa: E402
import protocol  # noqa: E402
import tune  # noqa: E402
from controller_index import analyse_plan, tenant_box, tenant_objective  # noqa: E402
from harness.config import RunSpec  # noqa: E402
from interaction_index import joint_choice, remainder_table  # noqa: E402
from tunable_planner import TunablePlanner  # noqa: E402
from width import CACHE_RADIUS_FOR_WIDTH, WidthController  # noqa: E402

CSV = EVAL / "results" / "metrics_exploratory_knobs.csv.gz"
FULL = RESEARCH / "comparators" / "full"
SEARCHES = ("joint", "per_knob", "one_knob")
CONFIGS, TUNING_WORKLOADS = 16, 24
LOAD, QUALITY, WIDE = 16.0, 1.0, 8
KNOBS = ("replicas", "cache_mb", "tier")
REFERENCES, REFERENCE_ITERATIONS = ("static", "lb2"), 120
TIERS = ("small", "mid", "large", "none")


@dataclass(frozen=True)
class Condition:
    """One comparison: a campaign of WP9 (`folder`), or a setting in which the knobs have work."""

    name: str
    plant: str
    mix: str = "own"
    budget: str = "enforced"
    folder: str = ""
    load: float = 1.0
    quality: float = 0.0
    width: int = 2
    searches_only: bool = False
    configs: int = CONFIGS              # of WP9's own draws, from the first
    tuning: int = TUNING_WORKLOADS


CAMPAIGNS = (
    Condition("A own", "A", folder="plantA_own_large_s120_enforced_ca352ebd"),
    Condition("A own, plant budget", "A", budget="plant", folder="plantA_own_large_s120_plant_e127c3ed"),
    Condition("A native", "A", mix="native", folder="plantA_native_large_s120_enforced_4fed2d72"),
    Condition("B own", "B", folder="plantB_own_large_s120_enforced_58b57ad3"),
    Condition("B own, plant budget", "B", budget="plant", folder="plantB_own_large_s120_plant_364b32ea"),
    Condition("B native", "B", mix="native", folder="plantB_native_large_s120_enforced_66059292"),
)
WITH_WORK = (
    Condition("A quality", "A", quality=QUALITY),
    Condition("B quality", "B", quality=QUALITY),
    Condition("B load", "B", load=LOAD),
    Condition("B load and quality", "B", load=LOAD, quality=QUALITY),
    Condition("B load and quality, wide", "B", load=LOAD, quality=QUALITY, width=WIDE),
)
SWEEP = tuple(Condition(f"B load {load:g}", "B", load=load, searches_only=True) for load in (2.0, 4.0, 8.0, 32.0))
WHOLE_BUDGET = tuple(dataclasses.replace(c, name=f"{c.name}, whole tuning budget", configs=64, tuning=120)
                     for c in WITH_WORK if c.load == LOAD and c.width == 2)
CONDITIONS = {c.name: c for c in (*CAMPAIGNS, *WITH_WORK, *SWEEP, *WHOLE_BUDGET)}


@dataclass(frozen=True)
class Job:
    condition: str
    phase: str          # "tuning", "evaluation", "reference" or "refusals"
    arm: str
    config: int
    workload: str


class Planner(WidthController, TunablePlanner):
    """WP9's tunable planner with a settable step, which can keep the index of its decisions, or whom each
    plan refuses and whether a joint search would have refused them too."""

    log: list | None = None             # the runner puts a list here for the run whose decisions it wants
    only_refusals = False

    def plan(self, *args, **kwargs):
        plans = super().plan(*args, **kwargs)
        if Planner.log is not None and Planner.only_refusals:
            Planner.log.append(self._refused())
        elif Planner.log is not None:
            Planner.log.extend(analyse_plan(self))
        return plans

    def _refused(self) -> dict[str, tuple[bool, int]]:
        """The tenants whose requests this plan refuses: whether the best point of the tenant's box would
        serve them, by the planner's own weights and forecast, and the replicas the plan leaves the tenant."""
        looks = {}
        with self._believed():
            for tid, state in self._last_plan_ctx[0].items():
                if state.tier == "none":
                    phi, base, anchor = tenant_objective(self, tid)
                    box = tenant_box(self, tid, base)
                    best = joint_choice(box, remainder_table(box, phi, anchor))
                    looks[tid] = (best is not None and best[KNOBS.index("tier")] != "none", state.replicas)
        return looks


@contextmanager
def planners_of(condition: Condition, log: list | None, only_refusals: bool = False) -> Iterator[None]:
    """Build the planner arms with the condition's step, and log their decisions if asked."""
    published = arms.FACTORIES["wp9_planner"]

    def factory(configs: dict, **params) -> Planner:
        if condition.width == 2:        # the published lattice, exactly
            return Planner(configs, **params)
        return Planner(configs, replica_radius=condition.width,
                       cache_radius=CACHE_RADIUS_FOR_WIDTH[condition.width], **params)

    arms.FACTORIES["wp9_planner"], Planner.log, Planner.only_refusals = factory, log, only_refusals
    try:
        yield
    finally:
        arms.FACTORIES["wp9_planner"], Planner.log, Planner.only_refusals = published, None, False


def run_of(condition: Condition, workload: str) -> RunSpec:
    """WP9's own run of this workload, its demand included, with the condition's load on the replicas."""
    args = tune.parse_args(["--plant", condition.plant, "--mix", condition.mix, "--budget", condition.budget])
    run = tune.build_runs(args, [workload])[workload]
    form = ((key, value / condition.load if key == "replica_capacity_wu" else value) for key, value in run.model_form)
    return dataclasses.replace(run, model_form=tuple(form))


@lru_cache(maxsize=None)
def configurations(condition: Condition, arm: str) -> tuple[dict, ...]:
    if condition.folder:
        chosen = json.loads((FULL / condition.folder / "tuned.json").read_text(encoding="utf-8"))
        return tuple(chosen["arms"][arm]["configs"])
    return tuple(arms.sample_configs(arm, condition.configs, tune.DEFAULT_SEED, condition.quality))


def use_of_knobs(rows: pd.DataFrame) -> dict[str, float]:
    """What a run did with its knobs: how long it held each setting, and how often it changed one."""
    rows = rows.sort_values(["tenant", "step"])
    before = rows.groupby("tenant")[list(KNOBS)].shift()
    later = before.replicas.notna()
    changed = rows.loc[later, list(KNOBS)].ne(before.loc[later])
    return {"tenant_steps": len(rows), "one_replica": int((rows.replicas == 1).sum()),
            "replicas": int(rows.replicas.sum()), "start_cache": int((rows.cache_mb == 128).sum()),
            **{f"tier_{t}": int((rows.tier == t).sum()) for t in TIERS},
            "intervals": int(later.sum()), **{f"moved_{k}": int(changed[k].sum()) for k in KNOBS},
            "moved_two": int((changed.sum(axis=1) >= 2).sum())}


def index_of(log: list[dict]) -> dict[str, float]:
    """The interaction index and the one-step loss over a run's decisions."""
    inside = [row for row in log if row["theorem1_applies"]]
    return {"decisions": len(log), "inside": len(inside),
            "violations": sum(not -1e-9 <= row["loss"] <= row["index"] + 1e-9 for row in inside),
            "index_sum": sum(row["index"] for row in inside), "loss_sum": sum(row["loss"] for row in inside),
            "phi_sum": sum(abs(row["phi_joint"]) for row in inside),
            "costly": sum(row["disagree_with_loss"] for row in inside)}


def run(job: Job) -> dict:
    condition = CONDITIONS[job.condition]
    evaluation = job.phase == "evaluation"
    log: list[dict] | None = [] if evaluation and job.arm == "joint" else None
    params = configurations(condition, job.arm)[job.config]
    spec = dataclasses.replace(run_of(condition, job.workload), store_timeseries=evaluation)
    with planners_of(condition, log):
        result = arms.execute(job.arm, params, spec, condition.budget)
    scores = protocol.objective(result["metrics"], result["tenants"], condition.quality)
    row = {**dataclasses.asdict(job), **scores}
    if evaluation:
        row |= use_of_knobs(pd.DataFrame(result["timeseries"]))
    return row | (index_of(log) if log is not None else {})


def refusal_counts(log: list[dict[str, tuple[bool, int]]]) -> dict[str, int]:
    """Over a run's plans, each a map from the tenants it refuses to what Planner._refused says of them: the
    decisions that refuse; those a joint search would have served; those that come at or after such a missed
    chance, until the tenant is served again; and those that leave the tenant one replica."""
    missed: set[str] = set()
    after = 0
    for plan in log:
        missed = {tid for tid, (would_serve, _) in plan.items() if would_serve or tid in missed}
        after += len(missed)
    looks = [look for plan in log for look in plan.values()]
    return {"refusing": len(looks), "would_serve": sum(would_serve for would_serve, _ in looks),
            "after_missed": after, "at_one": sum(replicas == 1 for _, replicas in looks)}


def refusals(job: Job) -> list[dict]:
    """A held-out run again, asked of every refusal whether a joint search would have made it too."""
    condition, log = CONDITIONS[job.condition], []
    with planners_of(condition, log, only_refusals=True):
        result = arms.execute(job.arm, configurations(condition, job.arm)[job.config],
                              run_of(condition, job.workload), condition.budget)
    scores = protocol.objective(result["metrics"], result["tenants"], condition.quality)
    return [{**dataclasses.asdict(job), **scores, **refusal_counts(log)}]


def refusal_jobs(condition: Condition) -> list[Job]:
    """The searches' held-out runs in the CSV, at the configurations they were made with."""
    runs = pd.read_csv(CSV, float_precision="round_trip")
    made = runs[(runs.condition == condition.name) & (runs.phase == "evaluation") & runs.arm.isin(SEARCHES)]
    return [Job(condition.name, "refusals", r.arm, int(r.config), r.workload) for r in made.itertuples()]


def reference(job: Job) -> list[dict]:
    """The hindsight lines of one held-out workload: the best fixed plan, and LB2, which no controller
    inside the planners' published move limits and the cluster caps can beat."""
    run = run_of(CONDITIONS[job.condition], job.workload)
    lines = tune._reference({"run": run, "iterations": REFERENCE_ITERATIONS})
    return [{**dataclasses.asdict(job), "arm": line, "J": lines[line]} for line in REFERENCES]


def reference_jobs(condition: Condition) -> list[Job]:
    return [Job(condition.name, "reference", "", -1, workload) for workload in protocol.pick_workloads("evaluation")]


def campaign_jobs(condition: Condition) -> list[Job]:
    """The held-out runs of one campaign at each arm's overall configuration."""
    runs = pd.read_csv(FULL / condition.folder / "runs.csv.gz", low_memory=False)
    chosen = runs[(runs.phase == "evaluation") & runs.granularities.astype(str).str.contains("overall")]
    return [Job(condition.name, "evaluation", r.arm, int(r.config), r.workload) for r in chosen.itertuples()]


def arms_of(condition: Condition) -> tuple[str, ...]:
    """WP9's five arms; in the sweep the three searches; at wide steps the two compared, since a step
    binds only planners."""
    if condition.width != 2:
        return SEARCHES[:2]
    return SEARCHES if condition.searches_only else arms.TUNED


def tuning_jobs(condition: Condition) -> list[Job]:
    return [Job(condition.name, "tuning", arm, config, workload) for arm in arms_of(condition)
            for config in range(condition.configs)
            for workload in protocol.pick_workloads("tuning", condition.tuning)]


def selected(tuning: list[dict]) -> dict[tuple[str, str], int]:
    """{(condition, arm): configuration} by WP9's rule: the lowest mean J over the tuning workloads."""
    picks = {}
    for name in dict.fromkeys(row["condition"] for row in tuning):
        rows = [row for row in tuning if row["condition"] == name]
        classes = {w: protocol.workload_class(w) for w in {row["workload"] for row in rows}}
        for arm, pick in protocol.select(rows, classes).items():
            picks[name, arm] = pick["overall"].config
    return picks


def evaluation_jobs(picks: dict[tuple[str, str], int]) -> list[Job]:
    return [Job(name, "evaluation", arm, config, workload) for (name, arm), config in picks.items()
            for workload in protocol.pick_workloads("evaluation")]


def save(rows: list[dict]) -> int:
    """Put the rows in the CSV in place of the earlier ones of their conditions and phases; how many it
    holds now."""
    fresh = pd.DataFrame(rows)
    if CSV.exists():
        kept = pd.read_csv(CSV, float_precision="round_trip")
        renewed = set(zip(fresh.condition, fresh.phase, strict=True))
        replaced = kept.set_index(["condition", "phase"]).index.isin(renewed)
        fresh = pd.concat([kept[~replaced], fresh], ignore_index=True)
    order = {name: i for i, name in enumerate(CONDITIONS)}
    fresh = fresh.sort_values(["condition", "phase", "arm", "config", "workload"],
                              key=lambda c: c.map(order) if c.name == "condition" else c, ignore_index=True)
    counts = [c for c in fresh.columns if fresh[c].dtype == float and (fresh[c].dropna() % 1 == 0).all()]
    write_csv(fresh.astype({c: "Int64" for c in counts}), CSV)
    return len(fresh)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--processes", type=int, default=7)
    ap.add_argument("--only", nargs="+", choices=tuple(CONDITIONS), default=tuple(CONDITIONS), metavar="CONDITION")
    passes = ap.add_mutually_exclusive_group()
    passes.add_argument("--references", action="store_true", help="the clairvoyant lines, where J has no quality price")
    passes.add_argument("--refusals", action="store_true", help="the refusals of the planners' held-out runs with work")
    args = ap.parse_args()
    started = time.time()
    chosen = [CONDITIONS[name] for name in args.only]
    if args.references or args.refusals:
        chosen = [c for c in chosen if not c.folder and (args.refusals or c.quality == 0.0)]
    with ProcessPoolExecutor(args.processes) as pool:
        for condition in chosen:                                        # saved one by one: a stop loses one
            if args.references:
                rows = [row for lines in pool.map(reference, reference_jobs(condition)) for row in lines]
            elif args.refusals:
                rows = [row for lines in pool.map(refusals, refusal_jobs(condition)) for row in lines]
            elif condition.folder:
                rows = list(pool.map(run, campaign_jobs(condition)))
            else:
                rows = list(pool.map(run, tuning_jobs(condition)))
                rows += pool.map(run, evaluation_jobs(selected(rows)))
            print(f"{condition.name}: {len(rows):,} runs, the CSV holds {save(rows):,}, "
                  f"{(time.time() - started) / 60:.1f} min", flush=True)
    print(f"wrote {CSV.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
