"""queue_design.json: the loads, the tuned planners of queue/refined.json and the tests of H12.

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
import queue_refine  # noqa: E402
import queue_tuning as tuning  # noqa: E402
from memory_design import MARGIN, above, test, within  # noqa: E402

CHOICES, DESIGN = HERE / "queue" / queue_refine.REFINED, HERE / "queue_design.json"
FIXED = "static"
UNSEEN, TOLD, FRESH, AHEAD, SEES = tuning.ARMS
LIGHTEST, HEAVIEST = (tuning.name_of(tuning.LOADS[i]) for i in (0, -1))
WORKLOADS, ALPHA = 400, 0.05
MUCH = 0.10                 # beside MARGIN, H10's 2%


def tests() -> dict[str, dict]:
    others, half = [arm for arm in tuning.ARMS if arm != SEES], tuning.name_of(4.0)
    return {
        "H12a": test("with the plant's law and a margin of its own, a planner that is not told the queue costs more "
                     "than one that is, by more than 2%", [above(HEAVIEST, AHEAD, SEES, MARGIN)]),
        "H12b": test("where one replica is mostly enough, none of the other four planners differs from the one that "
                     "sees by more than 2%", [c for arm in others for c in within(LIGHTEST, arm, SEES)]),
        "H12c": test("what the sight is worth grows with the load: between 2% and 10% at 4 times the demand, more "
                     "than 10% at 16 times", [above(half, AHEAD, SEES, MARGIN), {half: {SEES: 1 + MUCH, AHEAD: -1}},
                                              above(HEAVIEST, AHEAD, SEES, MUCH)]),
        "H12d": test("H10's planner that forgets costs more than the one that remembers, by more than 2%, when both "
                     "have a tuned margin", [above(HEAVIEST, TOLD, SEES, MARGIN)]),
        "H12e": test("not carrying on what one step ahead leaves to the next costs more than not being told the queue",
                     [{HEAVIEST: {FRESH: 1, AHEAD: -2, SEES: 1}}]),
        "H12f": test("the planner that sees costs less than the best fixed plan in hindsight, and the one that is not "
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
