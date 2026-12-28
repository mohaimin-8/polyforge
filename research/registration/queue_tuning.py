"""H12, before its registration: four planners tuned at every load, on the plant that follows every request.

The four are joint search with nothing changed but what it makes of the requests that wait (queue_sight.py): not told,
told as if they came again, counted once, carried along by the model. The rule is WP9's, as in H10 (memory_tuning.py):
64 configurations, the first the arm's defaults, the same ones for all four; the lowest mean J is chosen, and a
configuration that failed once is out. Two things differ from H10:

  - the plant is request_plant.py, whose way of serving met WP11c's target, and not the one that missed it;
  - a configuration runs on 60 of WP9's tuning workloads, not on all 120. By H10's own tuning runs, drawn again 400
    times, this costs an arm 0.0 to 0.3 % of J on average.

    python queue_tuning.py tune --shard 3 --shards 40 --out rows/3.csv.gz    # one job of the CI matrix
    python queue_tuning.py select --rows rows --out queue                    # tuning.csv.gz and choices.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple, Sequence

import pandas as pd

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parent
sys.path[:0] = [str(HERE), str(RESEARCH / "analysis"), str(RESEARCH / "plant2")]
import exploratory_knobs as knobs  # noqa: E402
import memory_planner  # noqa: E402
import queue_sight  # noqa: E402
import request_plant  # noqa: E402

ARMS = ("joint_unseen", "joint", "joint_once", "joint_memory")
LOADS = (1.0, 2.0, 4.0, 8.0, 16.0)
CONFIGS, TUNING_WORKLOADS = 64, 60
KEYS = ["setting", "arm", "config", "workload"]
TUNING, CHOICES = "tuning.csv.gz", "choices.json"


def name_of(load: float) -> str:
    return f"load {load:g}"


SETTINGS = {name_of(x): knobs.Condition(name_of(x), "B", load=x, configs=CONFIGS, tuning=TUNING_WORKLOADS)
            for x in LOADS}


class Job(NamedTuple):
    setting: str
    arm: str
    config: int
    workload: str


def workloads() -> list[str]:
    return knobs.protocol.pick_workloads("tuning", TUNING_WORKLOADS)


def jobs() -> list[Job]:
    return [Job(setting, arm, config, w) for w in workloads() for setting in SETTINGS for arm in ARMS
            for config in range(CONFIGS)]


@lru_cache(maxsize=None)
def _draws() -> tuple[dict, ...]:
    return tuple(knobs.arms.sample_configs("joint", CONFIGS, knobs.tune.DEFAULT_SEED))


def configurations() -> list[dict]:
    """WP9's draws for joint search, for all four."""
    return list(_draws())


def register() -> None:
    """Put the planners that are not WP9's own beside them, in this process."""
    memory_planner.register()
    queue_sight.register()


def run(job: Job) -> dict:
    """One tuning run; a failure is a row without a J, which rules its configuration out."""
    condition, row = SETTINGS[job.setting], {**job._asdict(), "J": math.nan, "error": ""}
    register()
    try:
        with request_plant.installed(condition.load), knobs.planners_of(condition, None):
            result = knobs.arms.execute(job.arm, configurations()[job.config],
                                        knobs.run_of(condition, job.workload), condition.budget)
        return {**row, "J": knobs.protocol.objective(result["metrics"], result["tenants"])["J"]}
    except Exception as exc:                    # recorded in the row
        return {**row, "error": f"{type(exc).__name__}: {exc}"}


def tune(todo: Sequence[Job], out: Path, processes: int) -> pd.DataFrame:
    out.parent.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(processes) as pool:
        rows = pd.DataFrame(list(pool.map(run, todo, chunksize=4)))
    knobs.write_csv(rows, out)
    return rows


def merged(folder: Path) -> pd.DataFrame:
    """The rows of every file in the folder, which must be the jobs, each once."""
    parts = [pd.read_csv(f, float_precision="round_trip", keep_default_na=False, na_values=[""])
             for f in sorted(folder.glob("**/*.csv.gz"))]
    rows = pd.concat(parts, ignore_index=True).sort_values(KEYS, ignore_index=True)
    if [Job(*key) for key in rows[KEYS].itertuples(index=False, name=None)] != sorted(jobs()):
        raise SystemExit("the files do not hold every tuning run exactly once")
    return rows.assign(error=rows.error.fillna(""))


def choices(rows: pd.DataFrame) -> dict[str, dict[str, dict]]:
    """setting -> arm -> the chosen configuration, its number and its mean J, by WP9's rule."""
    classes = {w: knobs.protocol.workload_class(w) for w in rows.workload.unique()}
    out: dict[str, dict[str, dict]] = {}
    for setting in SETTINGS:
        picks = knobs.protocol.select(rows[rows.setting == setting].assign(phase="tuning").to_dict("records"), classes)
        out[setting] = {arm: {"config": picks[arm]["overall"].config, "tuning_J": picks[arm]["overall"].mean_J,
                              "params": configurations()[picks[arm]["overall"].config]} for arm in ARMS}
    return out


def select(folder: Path, out: Path) -> dict:
    rows = merged(folder)
    out.mkdir(parents=True, exist_ok=True)
    knobs.write_csv(rows, out / TUNING)
    chosen = choices(rows)
    (out / CHOICES).write_text(json.dumps(chosen, indent=1) + "\n", encoding="utf-8", newline="\n")
    return chosen


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t, s = sub.add_parser("tune"), sub.add_parser("select")
    t.add_argument("--shard", type=int, default=0)
    t.add_argument("--shards", type=int, default=1)
    t.add_argument("--processes", type=int, default=4)
    s.add_argument("--rows", type=Path, required=True, help="the folder of the shards' files")
    for each in (t, s):
        each.add_argument("--out", type=Path, required=True)
    args, started = ap.parse_args(argv), time.time()
    if args.cmd == "tune":
        rows = tune(jobs()[args.shard::args.shards], args.out, args.processes)
        print(f"{len(rows):,} runs, {(rows.error != '').sum()} failed, {(time.time() - started) / 60:.1f} min")
        return 0
    for setting, of in select(args.rows, args.out).items():
        for arm, pick in of.items():
            print(f"{setting}, {arm}: configuration {pick['config']}, mean J {pick['tuning_J']:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
