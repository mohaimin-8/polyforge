"""H12, before its registration, after queue_zoom.py: the headrooms again, near what stands, until they stay.

The third round drew the headroom within a factor of 1.5 of the one that stood, and some of its better configurations
lie near an end of that. So each of the 25 choices runs again on the 60 tuning workloads with twelve headrooms, from
half its own to twice its own in even steps, the rest of its configuration as it is. The lowest mean J is chosen, and
what stands is kept if none is lower. The round is made again for everybody, from what then stands, until it lowers no
planner's mean J by more than the 2% that the tests ask for (`largest_fall`). The fourth round took 5.5% from one of
them, which then stood at the end of what it had tried; so there is a fifth.

    python queue_settle.py tune --round 5 --shard 3 --shards 40 --out rows/3.csv.gz     # one job of the CI matrix
    python queue_settle.py select --round 5 --rows rows --out queue            # settling-5.csv.gz and settled-5.json
"""

from __future__ import annotations

import json
import sys
import time
from functools import partial
from pathlib import Path
from typing import Mapping

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import queue_tuning as tuning  # noqa: E402
import queue_zoom  # noqa: E402
from queue_refine import Job, best_headrooms, run  # noqa: E402

STEPS = (-6, -5, -4, -3, -2, -1, 1, 2, 3, 4, 5, 6)      # sixths of a doubling
QUEUE = HERE / "queue"
ROUNDS = (4, 5)


def runs_of(number: int) -> str:
    return f"settling-{number}.csv.gz"


def choices_of(number: int) -> str:
    return f"settled-{number}.json"


def what_stands(number: int) -> dict:
    """The choices before this round."""
    name = queue_zoom.CHOSEN if number == ROUNDS[0] else choices_of(number - 1)
    return json.loads((QUEUE / name).read_text(encoding="utf-8"))


def jobs(standing: Mapping[str, Mapping[str, Mapping]]) -> list[Job]:
    return [Job(setting, arm, float(f"{pick['params']['headroom'] * 2 ** (step / 6):.6g}"), w)
            for w in tuning.workloads() for setting, of in standing.items() for arm, pick in of.items()
            for step in STEPS]


def settled(rows: pd.DataFrame, standing: Mapping[str, Mapping[str, Mapping]]) -> dict[str, dict[str, dict]]:
    """What stands, with a better headroom where one was found."""
    best = best_headrooms(rows, standing)

    def made(setting: str, arm: str, first: Mapping) -> dict:
        tuning_J, headroom = best[setting, arm]
        return {"tuning_J": tuning_J, "params": {**first["params"], "headroom": headroom},
                "before": {"headroom": first["params"]["headroom"], "tuning_J": first["tuning_J"]}}
    return {setting: {arm: made(setting, arm, first) for arm, first in of.items()}
            for setting, of in standing.items()}


def largest_fall(made: Mapping[str, Mapping[str, Mapping]]) -> float:
    """The share of its mean J that the round took from the planner that gained most."""
    return max(1.0 - pick["tuning_J"] / pick["before"]["tuning_J"] for of in made.values() for pick in of.values())


def select(folder: Path, out: Path, number: int) -> dict:
    standing = what_stands(number)
    rows = tuning.merged(folder, jobs(standing))
    out.mkdir(parents=True, exist_ok=True)
    tuning.knobs.write_csv(rows, out / runs_of(number))
    made = settled(rows, standing)
    tuning.write_json(out / choices_of(number), made)
    return made


def main(argv: list[str] | None = None) -> int:
    args, started = tuning.parsed(argv, __doc__.splitlines()[0], number="--round"), time.time()
    if args.cmd == "tune":
        standing = what_stands(args.round)
        todo = tuning.share(jobs(standing), args.shard, args.shards)
        print(tuning.said(tuning.tune(todo, args.out, args.processes, partial(run, chosen=standing)), started))
        return 0
    made = select(args.rows, args.out, args.round)
    for setting, of in made.items():
        for arm, pick in of.items():
            print(f"{setting}, {arm}: headroom {pick['before']['headroom']:.2f} -> {pick['params']['headroom']:.2f}, "
                  f"mean J {pick['before']['tuning_J']:.4f} -> {pick['tuning_J']:.4f}")
    print(f"the largest fall: {100 * largest_fall(made):.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
