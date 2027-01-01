"""H12, before its registration, after queue_tuning.py: the chosen planners once more, with other headrooms.

The headroom is the one range that is not WP9's. queue_tuning.py drew it between 0.7 and 4, and some planners chose
one near an end of that. So each of its 25 choices, a planner at a load, runs again on the same 60 tuning workloads
with every headroom of GRID, which goes well beyond both ends, the rest of its configuration as it was. The rule stays:
the lowest mean J is chosen, now among the first choice and its twelve variants, and a headroom that failed once is out.

    python queue_refine.py tune --shard 3 --shards 40 --out rows/3.csv.gz    # one job of the CI matrix
    python queue_refine.py select --rows rows --out queue                    # refining.csv.gz and refined.json
"""

from __future__ import annotations

import json
import sys
import time
from functools import partial
from pathlib import Path
from typing import Mapping, NamedTuple

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import queue_tuning as tuning  # noqa: E402

GRID = (0.25, 0.35, 0.5, 0.7, 0.85, 1.0, 1.2, 1.5, 2.0, 3.0, 5.0, 8.0)
FIRST = HERE / "queue" / tuning.CHOICES
REFINING, REFINED = "refining.csv.gz", "refined.json"


class Job(NamedTuple):
    setting: str
    arm: str
    headroom: float
    workload: str


def jobs() -> list[Job]:
    return [Job(setting, arm, headroom, w) for w in tuning.workloads() for setting in tuning.SETTINGS
            for arm in tuning.ARMS for headroom in GRID]


def run(job: Job, chosen: Mapping[str, Mapping[str, Mapping]]) -> dict:
    params = {**chosen[job.setting][job.arm]["params"], "headroom": job.headroom}
    return {**job._asdict(), **tuning.scored(job.setting, job.arm, params, job.workload)}


def best_headrooms(rows: pd.DataFrame, chosen: Mapping[str, Mapping[str, Mapping]]
                   ) -> dict[tuple[str, str], tuple[float, float]]:
    """(load, planner) -> the lowest mean J among its own headroom and those of the runs, and the one that has it."""
    mean = rows.groupby(["setting", "arm", "headroom"]).J.agg(lambda js: js.mean(skipna=False))
    return {(setting, arm): min([(first["tuning_J"], first["params"]["headroom"]),
                                 *((float(J), h) for h, J in mean[setting, arm].dropna().items())])
            for setting, of in chosen.items() for arm, first in of.items()}


def refined(rows: pd.DataFrame, chosen: Mapping[str, Mapping[str, Mapping]]) -> dict[str, dict[str, dict]]:
    """The choices with a better headroom where one was found, and with what had been drawn beside it."""
    best = best_headrooms(rows, chosen)

    def made(setting: str, arm: str, first: Mapping) -> dict:
        tuning_J, headroom = best[setting, arm]
        return {"config": first["config"], "tuning_J": tuning_J, "params": {**first["params"], "headroom": headroom},
                "drawn": {"headroom": first["params"]["headroom"], "tuning_J": first["tuning_J"]}}
    return {setting: {arm: made(setting, arm, first) for arm, first in of.items()} for setting, of in chosen.items()}


def first_choices() -> dict:
    return json.loads(FIRST.read_text(encoding="utf-8"))


def select(folder: Path, out: Path) -> dict:
    rows = tuning.merged(folder, jobs())
    out.mkdir(parents=True, exist_ok=True)
    tuning.knobs.write_csv(rows, out / REFINING)
    made = refined(rows, first_choices())
    tuning.write_json(out / REFINED, made)
    return made


def main(argv: list[str] | None = None) -> int:
    args, started = tuning.parsed(argv, __doc__.splitlines()[0]), time.time()
    if args.cmd == "tune":
        work = partial(run, chosen=first_choices())
        todo = tuning.share(jobs(), args.shard, args.shards)
        print(tuning.said(tuning.tune(todo, args.out, args.processes, work), started))
        return 0
    for setting, of in select(args.rows, args.out).items():
        for arm, pick in of.items():
            print(f"{setting}, {arm}: headroom {pick['drawn']['headroom']:.2f} -> {pick['params']['headroom']:.2f}, "
                  f"mean J {pick['drawn']['tuning_J']:.4f} -> {pick['tuning_J']:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
