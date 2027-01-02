"""queue_design.json: the loads, the tuned planners (queue_settle.py) and the tests of H12.

Five planners (research/plant2/queue_sight.py) and the best fixed plan in hindsight run at every load that the planners
were tuned at, each planner with what was chosen for it there. A test is a list of weighted sums of the arms' J, each
of which has to be above zero (queue_score.py).

    python queue_design.py             # writes queue_design.json; the protocol then fixes it
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Mapping

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import queue_settle  # noqa: E402
import queue_tuning as tuning  # noqa: E402
from memory_design import MARGIN, Sums, above, test, within  # noqa: E402

CHOICES = HERE / "queue" / queue_settle.choices_of(queue_settle.ROUNDS[-1])
DESIGN = HERE / "queue_design.json"
FIXED = "static"
UNSEEN, TOLD, FRESH, AHEAD, SEES = tuning.ARMS
LIGHTEST, HEAVIEST = (tuning.name_of(tuning.LOADS[i]) for i in (0, -1))
WITH_WORK = [tuning.name_of(load) for load in (4.0, 8.0, 16.0)]     # the loads that keep the replicas busy
WORKLOADS, ALPHA = 400, 0.05
MUCH, LITTLE = 0.10, 0.05   # beside MARGIN, H10's 2%


def below(setting: str, arm: str, than: str, by: float) -> Sums:
    """J of `arm` exceeds that of `than` by less than the share `by`."""
    return {setting: {than: 1 + by, arm: -1}}


def tests() -> dict[str, dict]:
    others, four = [arm for arm in tuning.ARMS if arm != SEES], WITH_WORK[0]
    return {
        "H12a": test("a planner that is not told the queue costs more than the one with the same law that is, by more "
                     "than 10%, whichever of the two laws that is",
                     [above(HEAVIEST, AHEAD, SEES, MUCH), above(HEAVIEST, UNSEEN, TOLD, MUCH)]),
        "H12b": test("where one replica is mostly enough, none of the other four planners differs from the one that "
                     "sees by more than 2%", [c for arm in others for c in within(LIGHTEST, arm, SEES)]),
        "H12c": test("in between the sight is worth less: with the plant's law, more than 2% and less than 10%",
                     [above(four, AHEAD, SEES, MARGIN), below(four, AHEAD, SEES, MUCH)]),
        "H12d": test("told the queue and with a tuned headroom, the planner with the registered law costs less than 5% "
                     "more than the one with the plant's law",
                     [below(load, TOLD, SEES, LITTLE) for load in WITH_WORK]),
        "H12e": test("the sight is worth more than the law: a planner that is told the queue and has the registered "
                     "law costs less than one that has the plant's law and is not told",
                     [above(load, AHEAD, TOLD) for load in WITH_WORK]),
        "H12f": test("not carrying on what one step ahead leaves to the next costs more than not being told the queue",
                     [{HEAVIEST: {FRESH: 1, AHEAD: -2, SEES: 1}}]),
        "H12g": test("the planner that sees costs less than the best fixed plan in hindsight, and the one that is not "
                     "told costs more", [above(HEAVIEST, FIXED, SEES), above(HEAVIEST, AHEAD, FIXED)]),
    }


def settings(chosen: Mapping[str, Mapping[str, Mapping]]) -> dict[str, dict]:
    """WP9's plant B with its own tenants and an enforced budget, at each load, and the arms as tuned there."""
    if list(chosen) != list(tuning.SETTINGS) or any(set(arms) != set(tuning.ARMS) for arms in chosen.values()):
        raise SystemExit(f"{CHOICES.name} does not hold a choice for every planner at every load")
    return {name: {"plant": "B", "mix": "own", "budget": "enforced", "load": condition.load, "quality": 0.0,
                   "width": 2, "arms": {**{arm: dict(chosen[name][arm]["params"]) for arm in tuning.ARMS}, FIXED: {}}}
            for name, condition in tuning.SETTINGS.items()}


def design(chosen: Mapping[str, Mapping[str, Mapping]]) -> dict:
    return {"workloads": WORKLOADS, "alpha": ALPHA, "settings": settings(chosen), "tests": tests()}


def main() -> int:
    made = design(json.loads(CHOICES.read_text(encoding="utf-8")))
    DESIGN.write_text(json.dumps(made, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{DESIGN.name}: {len(made['settings'])} loads, {len(tuning.ARMS) + 1} arms, {len(made['tests'])} tests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
