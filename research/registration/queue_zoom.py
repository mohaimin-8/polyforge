"""H12, before its registration, after queue_refine.py: 64 new configurations for every planner at every load.

The second round gave some planners a headroom that the first could not give them, and left the rest of their
configuration, which had been chosen for another one. So all five are searched once more at every load, each with the
same effort: 64 new draws from WP9's ranges, the headroom within a factor of 1.5 of the one that stands. Each runs on 15
of the 60 tuning workloads, and the best eight on the other 45 as well. The lowest mean J over the 60 is chosen, and
what stands is kept if none is lower.

    python queue_zoom.py tune --shard 3 --shards 40 --out rows/3.csv.gz         # the first look, a job of the CI matrix
    python queue_zoom.py select --rows rows --out queue                         # looked.csv.gz
    python queue_zoom.py tune --best --shard 3 --shards 40 --out rows/3.csv.gz  # then the best eight, in the same way
    python queue_zoom.py select --best --rows rows --out queue                  # zoomed.csv.gz and chosen.json
"""

from __future__ import annotations

import json
import math
import sys
import time
from functools import lru_cache, partial
from pathlib import Path
from typing import Mapping

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import queue_refine  # noqa: E402
import queue_tuning as tuning  # noqa: E402

CONFIGS, FIRST_LOOK, KEPT, WITHIN = 64, 15, 8, 1.5
SEED = tuning.knobs.tune.DEFAULT_SEED + 1
STANDING, LOOKED = HERE / "queue" / queue_refine.REFINED, HERE / "queue" / "looked.csv.gz"
ZOOMED, CHOSEN = "zoomed.csv.gz", "chosen.json"
WHO = ["setting", "arm", "config"]


@lru_cache(maxsize=None)
def _draws() -> tuple[dict, ...]:
    tuning.queue_sight.register()
    return tuple(tuning.knobs.arms.sample_configs(tuning.ARMS[0], CONFIGS, SEED, include_default=False))


def near(drawn: float, standing: float) -> float:
    """A headroom within the factor WITHIN of the standing one, as far along there as the drawn one is in its range."""
    whole = tuning.queue_sight.HEADROOM
    along = math.log(drawn / whole.low) / math.log(whole.high / whole.low)
    return float(f"{standing * WITHIN ** (2 * along - 1):.6g}")


def configuration(standing: Mapping, draw: int) -> dict:
    """The draw-th new configuration of a planner whose standing one is given."""
    new = _draws()[draw]
    return {**new, "headroom": near(new["headroom"], standing["headroom"])}


def first_look() -> list[tuning.Job]:
    return [tuning.Job(setting, arm, draw, w) for w in tuning.knobs.protocol.pick_workloads("tuning", FIRST_LOOK)
            for setting in tuning.SETTINGS for arm in tuning.ARMS for draw in range(CONFIGS)]


def means(rows: pd.DataFrame) -> pd.Series:
    """The mean J of every configuration that never failed."""
    return rows.groupby(WHO).J.agg(lambda js: js.mean(skipna=False)).dropna()


def best_ones(looked: pd.DataFrame) -> list[tuning.Job]:
    """The KEPT best configurations of each planner at each load, on the workloads they have not met."""
    kept = means(looked).reset_index().sort_values(["J", "config"]).groupby(["setting", "arm"]).head(KEPT)
    who = sorted(kept[WHO].itertuples(index=False, name=None))
    return [tuning.Job(*each, w) for w in tuning.workloads() if w not in set(looked.workload) for each in who]


def run(job: tuning.Job, standing: Mapping[str, Mapping[str, Mapping]]) -> dict:
    params = configuration(standing[job.setting][job.arm]["params"], job.config)
    return {**job._asdict(), **tuning.scored(job.setting, job.arm, params, job.workload)}


def chosen(looked: pd.DataFrame, best: pd.DataFrame, standing: Mapping[str, Mapping[str, Mapping]]) -> dict:
    """What stands, or the new configuration with a lower mean J over all the workloads."""
    mean = means(pd.concat([looked, best]).merge(best[WHO].drop_duplicates()))

    def pick(setting: str, arm: str, first: Mapping) -> dict:
        before = {"headroom": first["params"]["headroom"], "tuning_J": first["tuning_J"]}
        of = mean[setting, arm]
        if not of.min() < first["tuning_J"]:
            return {"tuning_J": first["tuning_J"], "params": dict(first["params"]), "draw": None, "before": before}
        draw = int(of.idxmin())
        return {"tuning_J": float(of.min()), "params": configuration(first["params"], draw), "draw": draw,
                "before": before}
    return {setting: {arm: pick(setting, arm, first) for arm, first in of.items()} for setting, of in standing.items()}


def what_stands() -> dict:
    return json.loads(STANDING.read_text(encoding="utf-8"))


def select(rows: pd.DataFrame, out: Path, last: bool) -> None:
    """Write the rows of a step, and after the last one the choices."""
    out.mkdir(parents=True, exist_ok=True)
    tuning.knobs.write_csv(rows, out / (ZOOMED if last else LOOKED.name))
    if not last:
        return
    made = chosen(tuning.read_rows(LOOKED), rows, what_stands())
    tuning.write_json(out / CHOSEN, made)
    for setting, of in made.items():
        for arm, p in of.items():
            print(f"{setting}, {arm}: headroom {p['before']['headroom']:.2f} -> {p['params']['headroom']:.2f}, "
                  f"mean J {p['before']['tuning_J']:.4f} -> {p['tuning_J']:.4f}")


def main(argv: list[str] | None = None) -> int:
    args, started = tuning.parsed(argv, __doc__.splitlines()[0], "--best"), time.time()
    todo = best_ones(tuning.read_rows(LOOKED)) if args.best else first_look()
    if args.cmd == "select":
        select(tuning.merged(args.rows, todo), args.out, args.best)
        return 0
    work = partial(run, standing=what_stands())
    print(tuning.said(tuning.tune(tuning.share(todo, args.shard, args.shards), args.out, args.processes, work),
                      started))
    return 0


if __name__ == "__main__":
    sys.exit(main())
