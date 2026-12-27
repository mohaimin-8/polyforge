"""memory_design.json: the settings, the tuned arms of memory/choices.json and the tests of H10.

The two settings are H9's demand levels: WP9's own (`B own`) and 16 times it (`B load`), where work reaches the
replicas. Nine arms run in both: WP9's five, its three search planners once more with a model that remembers what is
waiting (research/plant2/memory_planner.py), and the best fixed plan in hindsight (memory_fixed.py). In `B load`
joint and per-knob search with memory run also with a wrong belief about the servers' speed, tuned as with the right
one. A test is a list of weighted sums of the arms' values, each of which has to be above zero (memory_score.py).

    python memory_design.py            # writes memory_design.json; the protocol then fixes it
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Mapping, Sequence

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "plant2")]
from memory_planner import BELIEFS, believing  # noqa: E402

CHOICES, DESIGN = HERE / "memory" / "choices.json", HERE / "memory_design.json"
LOADS = {"B own": 1.0, "B load": 16.0}
SEARCHES = ("joint", "per_knob", "one_knob")
REMEMBERING = tuple(f"{arm}_memory" for arm in SEARCHES)
CONTROLLERS = (*SEARCHES, "layers", "rules", *REMEMBERING)
FIXED = "static"
MISTAKEN = {believing(arm, speed): arm for arm in ("joint_memory", "per_knob_memory") for speed in BELIEFS}
SLOWER, FASTER = 0.75, 1.25          # the two beliefs with a test of their own; the others are described
WORKLOADS, ALPHA, MARGIN = 400, 0.05, 0.02

Sums = dict[str, dict[str, float]]


def above(setting: str, more: str, less: str, by: float = 0.0) -> Sums:
    """J of `more` exceeds that of `less` by more than the share `by`."""
    return {setting: {more: 1, less: -(1 + by)}}


def within(setting: str, arm: str, reference: str) -> list[Sums]:
    """J of `arm` lies within MARGIN of that of `reference`, on both sides."""
    return [{setting: {reference: 1 + MARGIN, arm: -1}}, {setting: {arm: 1, reference: -(1 - MARGIN)}}]


def test(claim: str, contrasts: Sequence[Sums], measure: str = "J") -> dict:
    return {"measure": measure, "claim": claim, "contrasts": list(contrasts)}


def tests() -> dict[str, dict]:
    own, load = LOADS
    others = [arm for arm in CONTROLLERS if arm != "joint"]
    return {
        "H10a": test("with work for the replicas, each of the three searches costs more with the model that forgets "
                     "than with the one that remembers",
                     [above(load, arm, f"{arm}_memory", MARGIN) for arm in SEARCHES]),
        "H10b": test("there, with the model that forgets, per-knob search is more than 2% worse than joint search",
                     [above(load, "per_knob", "joint", MARGIN)]),
        "H10c": test("there, with the model that remembers, per-knob search is within 2% of joint search",
                     within(load, "per_knob_memory", "joint_memory")),
        "H10d": test("there, with the model that remembers, one knob at a time is within 2% of joint search",
                     within(load, "one_knob_memory", "joint_memory")),
        "H10e": test("there, the layers and the rules are more than 2% worse than joint search with the model that "
                     "remembers", [above(load, arm, "joint_memory", MARGIN) for arm in ("layers", "rules")]),
        "H10f": test("there, joint search with the model that remembers costs less than the best fixed plan in "
                     "hindsight", [above(load, FIXED, "joint_memory")]),
        "H10g": test("at WP9's own demand, every other controller is within 2% of joint search",
                     [c for arm in others for c in within(own, arm, "joint")]),
        "H10h": test("at WP9's own demand, every controller is worse than the best fixed plan in hindsight",
                     [above(own, arm, FIXED) for arm in CONTROLLERS]),
        "H10i": test("with work for the replicas, joint search with a model that remembers and takes the servers for "
                     "25% slower than they are still costs less than with the model that forgets, by more than 2%",
                     [above(load, "joint", believing("joint_memory", SLOWER), MARGIN)]),
        "H10j": test("there, when it takes them for 25% faster, it costs more than the best fixed plan in hindsight",
                     [above(load, believing("joint_memory", FASTER), FIXED)]),
    }


def settings(chosen: Mapping[str, Mapping[str, Mapping]]) -> dict[str, dict]:
    """WP9's plant B with its own tenants and an enforced budget, at each demand level, and the arms as tuned there."""
    if set(chosen) != set(LOADS) or any(set(arms) != set(CONTROLLERS) for arms in chosen.values()):
        raise SystemExit(f"{CHOICES.name} does not hold a choice for every controller in every setting")
    tuned = {name: {arm: dict(arms[arm]["params"]) for arm in CONTROLLERS} for name, arms in chosen.items()}
    _, load = LOADS
    mistaken = {name: {arm: arms[base] for arm, base in MISTAKEN.items()} if name == load else {}
                for name, arms in tuned.items()}
    return {name: {"plant": "B", "mix": "own", "budget": "enforced", "load": times, "quality": 0.0, "width": 2,
                   "arms": {**tuned[name], **mistaken[name], FIXED: {}}} for name, times in LOADS.items()}


def design(chosen: Mapping[str, Mapping[str, Mapping]]) -> dict:
    return {"workloads": WORKLOADS, "alpha": ALPHA, "settings": settings(chosen), "tests": tests()}


def main() -> int:
    made = design(json.loads(CHOICES.read_text(encoding="utf-8")))
    DESIGN.write_text(json.dumps(made, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{DESIGN.name}: {', '.join(f'{len(of['arms'])} arms in {name}' for name, of in made['settings'].items())}; "
          f"{len(made['tests'])} tests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
