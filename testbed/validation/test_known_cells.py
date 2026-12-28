"""The queue model on the known cells: the share of sets that meet both targets, and the table."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import known_cells as kc  # noqa: E402

TARGETS = {"rank_correlation_min": 0.8, "median_abs_pct_error_max": 0.25}
OBS = np.linspace(0.1, 0.9, 40)


def test_the_chance_is_one_for_a_good_form_none_for_a_bad_one_and_seeded(monkeypatch):
    monkeypatch.setattr(kc, "DRAWS", 200)
    assert kc.chance(OBS * 1.1, OBS, 20, TARGETS) == 1.0 and kc.chance(1 - OBS, OBS, 20, TARGETS) == 0.0
    near = OBS * (1 + 0.25 * np.where(np.arange(40) % 2, 0.96, 1.04))
    share = kc.chance(near, OBS, 20, TARGETS)
    assert 0.1 < share < 0.9 and share == kc.chance(near, OBS, 20, TARGETS)


def test_the_table_has_a_line_per_form_and_both_sets(monkeypatch):
    monkeypatch.setattr(kc, "DRAWS", 20)
    a = {"attainment": {"pred": (OBS[:20] * 1.1).tolist(), "obs": OBS[:20].tolist(), "mape_median": 0.1,
                        "spearman": 1.0}}
    result = {"agreement": {f: a for f in kc.FORMS}, "cells": dict.fromkeys(range(20))}
    text = kc.report({"WP11": result, "WP11b": result}, TARGETS)
    assert text.count("| 10.0% | +1.00 | 10.0% | +1.00 | 100.0% |") == len(kc.FORMS) and "from the 40 cells" in text


def test_every_input_of_the_two_sets_is_in_the_repository():
    assert kc.TOKENS.exists()
    assert all((HERE / x).exists() for files in kc.SETS.values() for x in files)
