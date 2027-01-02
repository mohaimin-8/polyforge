"""H12's tuning in tables (queue/TUNING.md): what each round still gained, and whether effort makes the differences.

Tuned controllers raise two questions. Has the search settled? The report lists the mean J of every choice after every
round and the most that the last one still took from any planner. And would more or less effort change what the sight of
the queue is worth? For that, `expected_best` is the mean J of the best of k drawn configurations over every way to take
k of the 64 that the third round drew for a planner at a load: the curve of Dodge et al. (EMNLP 2019), by the unbiased
estimator of Tang et al. (ACL 2020). It uses the first look, in which all 64 met the same 15 workloads.

    python queue_effort.py
"""

from __future__ import annotations

import json
import sys
from math import comb
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import queue_refine  # noqa: E402
import queue_settle  # noqa: E402
import queue_tuning as tuning  # noqa: E402
import queue_zoom  # noqa: E402

QUEUE = HERE / "queue"
ROUNDS = (tuning.CHOICES, queue_refine.REFINED, queue_zoom.CHOSEN,
          *(queue_settle.choices_of(number) for number in queue_settle.ROUNDS))
REPORT = QUEUE / "TUNING.md"
EFFORTS = (1, 2, 4, 8, 16, 32, 64)
UNSEEN, TOLD, FRESH, AHEAD, SEES = tuning.ARMS
LAWS = {"the plant's": (AHEAD, SEES), "the registered": (UNSEEN, TOLD)}     # law -> without and with the sight

Choices = Mapping[str, Mapping[str, Mapping]]


def expected_best(js: Sequence[float], k: int) -> float:
    """The mean of the lowest of k of these, over every way to take k."""
    ordered = np.sort(js)
    ways = [comb(len(ordered) - 1 - i, k - 1) for i in range(len(ordered))]
    return float(sum(j * n for j, n in zip(ordered, ways)) / comb(len(ordered), k))


def by_effort(looked: pd.DataFrame, efforts: Sequence[int]) -> pd.DataFrame:
    """(load, law) x number of draws: how much higher the best without the sight is than the best with it, in %."""
    means = queue_zoom.means(looked)
    return pd.DataFrame({k: {(load, law): 100 * (expected_best(means[load, without], k) /
                                                 expected_best(means[load, with_it], k) - 1)
                             for load in tuning.SETTINGS for law, (without, with_it) in LAWS.items()}
                         for k in efforts})


def name_of(arm: str) -> str:
    return arm.removeprefix("joint_")


def round_table(rounds: Sequence[Choices]) -> list[str]:
    L = ["| load | planner | " + " | ".join(f"round {i + 1}" for i in range(len(rounds))) + " | headroom |",
         "|---|---|" + "---:|" * (len(rounds) + 1)]
    return [*L, *(f"| {load} | {name_of(arm)} | " + " | ".join(f"{r[load][arm]['tuning_J']:.4f}" for r in rounds) +
                  f" | {rounds[-1][load][arm]['params']['headroom']:.2f} |"
                  for load in tuning.SETTINGS for arm in tuning.ARMS), ""]


def sight_table(rounds: Sequence[Choices]) -> list[str]:
    """What the sight is worth after every round, with either law."""
    L = ["| load | law | " + " | ".join(f"round {i + 1}" for i in range(len(rounds))) + " |",
         "|---|---|" + "---:|" * len(rounds)]
    return [*L, *(f"| {load} | {law} | " + " | ".join(
        f"{100 * (r[load][without]['tuning_J'] / r[load][with_it]['tuning_J'] - 1):+.1f}%" for r in rounds) + " |"
        for load in tuning.SETTINGS for law, (without, with_it) in LAWS.items()), ""]


def effort_table(looked: pd.DataFrame, efforts: Sequence[int]) -> list[str]:
    L = ["| load | law | " + " | ".join(f"{k}" for k in efforts) + " |", "|---|---|" + "---:|" * len(efforts)]
    return [*L, *(f"| {load} | {law} | " + " | ".join(f"{x:+.1f}%" for x in row) + " |"
                  for (load, law), row in by_effort(looked, efforts).iterrows()), ""]


def last_gains(rounds: Sequence[Choices]) -> tuple[float, str, str]:
    """The largest share of a mean J that the last round took, and where."""
    before, after = rounds[-2:]
    return max((1 - after[s][a]["tuning_J"] / before[s][a]["tuning_J"], s, a) for s in after for a in after[s])


def report(rounds: Sequence[Choices], looked: pd.DataFrame, efforts: Sequence[int] = EFFORTS) -> str:
    gain, load, arm = last_gains(rounds)
    return "\n".join([
        "# H12's tuning, before its protocol", "",
        "Written by `research/registration/queue_effort.py` from the choices of the rounds (`queue/*.json`) and the "
        "third round's first look (`queue/looked.csv.gz`). Every planner had the same effort at every load. The "
        "workloads are WP9's tuning workloads, so nothing here is a result.", "",
        "## What the rounds gained", "",
        "The mean J of the choice over the 60 tuning workloads after every round, and the last headroom:", "",
        *round_table(rounds),
        f"The last round took {100 * gain:.1f}% at most from the mean J of a planner (`{name_of(arm)}` at {load}).", "",
        "## What the sight of the queue is worth, round by round", "",
        "How much higher the mean J is without the sight than with it, for the two planners with one law:", "",
        *sight_table(rounds),
        "## And with less effort", "",
        "The same difference if only the best of k configurations drawn in the third round were known, on average over "
        "every way to take k of the 64:", "",
        *effort_table(looked, efforts)])


def main() -> int:
    rounds = [json.loads((QUEUE / name).read_text(encoding="utf-8")) for name in ROUNDS]
    REPORT.write_text(report(rounds, tuning.read_rows(queue_zoom.LOOKED)), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
