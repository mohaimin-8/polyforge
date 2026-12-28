"""H10, before its registration: the arms tuned on the plant with memory (research/plant2/memory_plant.py).

WP9's protocol, unchanged but for the plant: 64 configurations per arm, the first the arm's own defaults, each on all
120 tuning workloads; the lowest mean J is chosen, and a configuration that failed once is out. The arms are WP9's
five and its three search planners once more with a model that remembers (research/plant2/memory_planner.py), on the
same 64 draws. The two settings are the registered plant's demand (`B own`) and sixteen times as many requests
(`B load`), as in H9. The choices go into memory_design.json, which the protocol then fixes.

    python memory_tuning.py tune --shard 3 --shards 20 --out shards/3.csv.gz    # one job of the CI matrix
    python memory_tuning.py tune --out shards/all.csv.gz --processes 8          # or all of it here
    python memory_tuning.py select --rows shards --out memory                   # tuning.csv.gz and the choices

`tune --have FILE` leaves out the runs which that file holds; `select --rows` takes files and folders, which together
hold every run.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import NamedTuple, Sequence

import pandas as pd

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parent
sys.path[:0] = [str(HERE), str(RESEARCH / "analysis"), str(RESEARCH / "plant2")]
import exploratory_knobs as knobs  # noqa: E402
import memory_planner  # noqa: E402
import memory_plant  # noqa: E402

ARMS = (*knobs.arms.TUNED, *memory_planner.ARMS)
CONFIGS, TUNING_WORKLOADS = 64, 120
SETTINGS = {name: knobs.Condition(name, "B", load=load, configs=CONFIGS, tuning=TUNING_WORKLOADS)
            for name, load in (("B own", 1.0), ("B load", 16.0))}
KEYS = ["setting", "arm", "config", "workload"]
TUNING = "tuning.csv.gz"


class Job(NamedTuple):
    setting: str
    arm: str
    config: int
    workload: str


def jobs(arms: Sequence[str] = ARMS) -> list[Job]:
    workloads = knobs.protocol.pick_workloads("tuning", TUNING_WORKLOADS)
    return [Job(setting, arm, config, w) for w in workloads for setting in SETTINGS for arm in arms
            for config in range(CONFIGS)]


def missing(have: Path) -> list[Job]:
    """The jobs whose runs a file of tuning runs does not hold."""
    held = {Job(*key) for key in pd.read_csv(have)[KEYS].itertuples(index=False, name=None)}
    return [job for job in jobs() if job not in held]


def configurations(arm: str) -> list[dict]:
    """WP9's draws; a planner that remembers has those of the planner it is made from."""
    return knobs.arms.sample_configs(memory_planner.ARMS.get(arm, arm), CONFIGS, knobs.tune.DEFAULT_SEED)


def run(job: Job) -> dict:
    """One tuning run; a failure is a row without a J, which rules its configuration out."""
    condition = SETTINGS[job.setting]
    row = {**job._asdict(), "J": math.nan, "error": ""}
    memory_planner.register()
    try:
        with memory_plant.installed(condition.load), knobs.planners_of(condition, None):
            result = knobs.arms.execute(job.arm, configurations(job.arm)[job.config],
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


def merged(paths: Sequence[Path]) -> pd.DataFrame:
    """The rows of every file named and of every file in a folder named, which must be the jobs, each once."""
    files = [f for p in paths for f in (sorted(p.glob("**/*.csv.gz")) if p.is_dir() else [p])]
    parts = [pd.read_csv(f, float_precision="round_trip", keep_default_na=False, na_values=[""]) for f in files]
    rows = pd.concat(parts, ignore_index=True).sort_values(KEYS, ignore_index=True)
    if [Job(*key) for key in rows[KEYS].itertuples(index=False, name=None)] != sorted(jobs()):
        raise SystemExit("the files do not hold every tuning run exactly once")
    return rows.assign(error=rows.error.fillna(""))


def choices(rows: pd.DataFrame) -> dict[str, dict[str, dict]]:
    """setting -> arm -> the chosen configuration, its number and its mean J, by WP9's rule."""
    classes = {w: knobs.protocol.workload_class(w) for w in rows.workload.unique()}
    out: dict[str, dict[str, dict]] = {}
    for setting in SETTINGS:
        own = rows[rows.setting == setting].assign(phase="tuning")
        picks = knobs.protocol.select(own.to_dict("records"), classes)
        out[setting] = {arm: {"config": pick["overall"].config, "tuning_J": pick["overall"].mean_J,
                              "params": configurations(arm)[pick["overall"].config]} for arm, pick in picks.items()}
    return out


def select(paths: Sequence[Path], out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    rows = merged(paths)
    knobs.write_csv(rows, out / TUNING)
    chosen = choices(rows)
    (out / "choices.json").write_text(json.dumps(chosen, indent=1) + "\n", encoding="utf-8", newline="\n")
    return chosen


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tune")
    t.add_argument("--shard", type=int, default=0)
    t.add_argument("--shards", type=int, default=1)
    t.add_argument("--out", type=Path, required=True)
    t.add_argument("--processes", type=int, default=4)
    t.add_argument("--have", type=Path, help="runs that are there already")
    s = sub.add_parser("select")
    s.add_argument("--rows", type=Path, nargs="+", required=True, help="the shards' files, or their folders")
    s.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    started = time.time()
    if args.cmd == "tune":
        todo = missing(args.have) if args.have else jobs()
        rows = tune(todo[args.shard::args.shards], args.out, args.processes)
        print(f"{len(rows):,} runs, {(rows.error != '').sum()} failed, {(time.time() - started) / 60:.1f} min")
        return 0
    for setting, arms in select(args.rows, args.out).items():
        for arm, pick in arms.items():
            print(f"{setting}, {arm}: configuration {pick['config']}, mean J {pick['tuning_J']:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
