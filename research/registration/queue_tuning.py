"""H12, before its registration: five planners tuned at every load, on the plant that follows every request.

The five are joint search with two things changed, the law by which it works out lateness and what it is told of the
requests that wait, and with a headroom each (queue_sight.py). The rule is WP9's, as in H10 (memory_tuning.py): 64
configurations, the first the defaults, the same ones for all five; the lowest mean J is chosen, and a configuration
that failed once is out. Three things differ from H10:

  - the plant is request_plant.py, whose way of serving met WP11c's target, and not the one that missed it;
  - the headroom is tuned with the rest, so the 64 are new draws;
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
from typing import Callable, Mapping, NamedTuple, Sequence

import pandas as pd

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parent
sys.path[:0] = [str(HERE), str(RESEARCH / "analysis"), str(RESEARCH / "plant2")]
import exploratory_knobs as knobs  # noqa: E402
import queue_sight  # noqa: E402
import request_plant  # noqa: E402

ARMS = queue_sight.ARMS
LOADS = (1.0, 2.0, 4.0, 8.0, 16.0)
CONFIGS, TUNING_WORKLOADS = 64, 60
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
    queue_sight.register()
    return tuple(knobs.arms.sample_configs(ARMS[0], CONFIGS, knobs.tune.DEFAULT_SEED))


def configurations() -> list[dict]:
    """The first arm's draws, for all five: their ranges are the same."""
    return list(_draws())


def scored(setting: str, arm: str, params: Mapping, workload: str) -> dict:
    """The J of one tuning run; a failure has none, which rules its configuration out."""
    condition = SETTINGS[setting]
    queue_sight.register()
    try:
        with request_plant.installed(condition.load), knobs.planners_of(condition, None):
            result = knobs.arms.execute(arm, params, knobs.run_of(condition, workload), condition.budget)
        return {"J": knobs.protocol.objective(result["metrics"], result["tenants"])["J"], "error": ""}
    except Exception as exc:                    # recorded in the row
        return {"J": math.nan, "error": f"{type(exc).__name__}: {exc}"}


def run(job: Job) -> dict:
    return {**job._asdict(), **scored(job.setting, job.arm, configurations()[job.config], job.workload)}


def tune(todo: Sequence[NamedTuple], out: Path, processes: int,
         work: Callable[[NamedTuple], dict] = run) -> pd.DataFrame:
    out.parent.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(processes) as pool:
        rows = pd.DataFrame(list(pool.map(work, todo, chunksize=4)))
    knobs.write_csv(rows, out)
    return rows


def share(todo: Sequence[NamedTuple], shard: int, shards: int) -> list[NamedTuple]:
    """One shard of jobs that are listed a workload at a time, the same ones for each. It moves on by one with every
    workload, so that no shard has the slow configurations."""
    width = sum(job.workload == todo[0].workload for job in todo)
    return [job for k, job in enumerate(todo) if (k + k // width) % shards == shard]


def read_rows(path: Path) -> pd.DataFrame:
    rows = pd.read_csv(path, float_precision="round_trip", keep_default_na=False, na_values=[""])
    return rows.assign(error=rows.error.fillna(""))


def merged(folder: Path, todo: Sequence[NamedTuple]) -> pd.DataFrame:
    """The rows of every file in the folder, which must be these jobs, each once."""
    keys = list(todo[0]._fields)
    rows = pd.concat([read_rows(f) for f in sorted(folder.glob("**/*.csv.gz"))], ignore_index=True)
    rows = rows.sort_values(keys, ignore_index=True)
    if list(rows[keys].itertuples(index=False, name=None)) != sorted(tuple(job) for job in todo):
        raise SystemExit("the files do not hold every tuning run exactly once")
    return rows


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
    rows = merged(folder, jobs())
    out.mkdir(parents=True, exist_ok=True)
    knobs.write_csv(rows, out / TUNING)
    chosen = choices(rows)
    write_json(out / CHOICES, chosen)
    return chosen


def write_json(path: Path, chosen: Mapping) -> None:
    path.write_text(json.dumps(chosen, indent=1) + "\n", encoding="utf-8", newline="\n")


def parsed(argv: list[str] | None, about: str, *flags: str, number: str | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=about)
    sub = ap.add_subparsers(dest="cmd", required=True)
    t, s = sub.add_parser("tune"), sub.add_parser("select")
    t.add_argument("--shard", type=int, default=0)
    t.add_argument("--shards", type=int, default=1)
    t.add_argument("--processes", type=int, default=4)
    s.add_argument("--rows", type=Path, required=True, help="the folder of the shards' files")
    for each in (t, s):
        each.add_argument("--out", type=Path, required=True)
        for flag in flags:
            each.add_argument(flag, action="store_true")
        if number:
            each.add_argument(number, type=int, required=True)
    return ap.parse_args(argv)


def said(rows: pd.DataFrame, started: float) -> str:
    return f"{len(rows):,} runs, {(rows.error != '').sum()} failed, {(time.time() - started) / 60:.1f} min"


def main(argv: list[str] | None = None) -> int:
    args, started = parsed(argv, __doc__.splitlines()[0]), time.time()
    if args.cmd == "tune":
        print(said(tune(jobs()[args.shard::args.shards], args.out, args.processes), started))
        return 0
    for setting, of in select(args.rows, args.out).items():
        for arm, pick in of.items():
            print(f"{setting}, {arm}: configuration {pick['config']}, mean J {pick['tuning_J']:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
