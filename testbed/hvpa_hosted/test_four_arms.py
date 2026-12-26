"""The hosted design's fourth arm: its orders, its target and its contrasts."""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import four_arms  # noqa: E402

RESEARCH = HERE.parents[1] / "research" / "hvpa"
PREDICTIONS = json.loads((RESEARCH / "predictions.json").read_text(encoding="utf-8"))


def test_every_arm_takes_every_place_once_and_follows_every_other_arm_once():
    assert all(sorted(row) == sorted(four_arms.ARMS) for row in four_arms.ORDERS)
    assert all(len({row[place] for row in four_arms.ORDERS}) == 4 for place in range(4))
    after = Counter(pair for row in four_arms.ORDERS for pair in zip(row, row[1:]))
    assert len(after) == 12 and set(after.values()) == {1}


def test_24_schedules_hold_every_pair_of_a_shape_and_an_order():
    pairs = {(k % 6, four_arms.order(k)) for k in range(24)}
    assert len(pairs) == 24
    for start in range(0, 48, four_arms.BLOCK):
        block = [four_arms.order(k) for k in range(start, start + four_arms.BLOCK)]
        assert set(Counter(block).values()) == {3}


def test_the_rate_target_is_the_twins(monkeypatch):
    import service_plant
    import twin

    plant = service_plant.from_calibration(RESEARCH / "calibration.json")
    for sigma in ("0.05", "0.2"):
        share = PREDICTIONS["tuned_targets"][sigma]["rate_default"]
        own = twin.HpaVpa("rate", plant, "default", target=share).target_rps
        assert four_arms.rate_target(PREDICTIONS, float(sigma)) == pytest.approx(own)


def test_each_live_regime_gets_a_contrast_against_a2_and_keeps_the_other_two():
    with_gain = {**PREDICTIONS, "regimes": [{**r, "gain_vs_A2": 0.5 + i / 100}
                                            for i, r in enumerate(PREDICTIONS["regimes"])]}
    got = four_arms.contrasts(with_gain)
    assert [c for c in got if c["arm"] != "A2"] == four_arms._three(PREDICTIONS)
    a2 = {(c["width"], c["sigma"]): c for c in got if c["arm"] == "A2"}
    assert set(a2) == {(r["width"], r["sigma"]) for r in PREDICTIONS["live_regimes"]}
    gains = {(r["width"], r["sigma"]): r["gain_vs_A2"] for r in with_gain["regimes"]}
    assert all(c["gain"] == gains[key] and c["target"] == four_arms.rate_target(PREDICTIONS, key[1])
               for key, c in a2.items())
    for _, _, targets, group in four_arms.regimes(with_gain):
        assert set(targets) == set(four_arms.ARMS) and [c["arm"] for c in group] == ["A3", "A1", "A2"]


def test_predictions_without_a2s_gain_give_a_target_but_no_size():
    a2 = next(c for c in four_arms.contrasts(PREDICTIONS) if c["arm"] == "A2")
    assert a2["target"] > 0 and math.isnan(a2["gain"])
    assert four_arms.pilot.sample_sizes([0.1, 0.3], 1.0, a2["gain"])["n_superiority"] is None
