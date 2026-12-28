"""The two tests of the account: they see an association inside the regimes, and nothing else."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import account  # noqa: E402
import hosted  # noqa: E402

PREDICTIONS = json.loads((hosted.REPO / "research" / "hvpa" / "predictions.json").read_text(encoding="utf-8"))
LAPTOP_PILOT = hosted.TESTBED / "hvpa" / "pilot_runs"
SIZES = {"a": 40, "b": 20, "c": 30}


def rows(seed: int, slope: float, regime_step: float = 0.0, of_index: float = 0.0) -> list[account.Row]:
    """Schedules whose gain follows the loss (and the index) with these slopes, plus noise and a step per regime."""
    rng, out = np.random.default_rng(seed), []
    for step, (regime, n) in enumerate(SIZES.items()):
        loss, index = rng.normal(size=n) + regime_step * step, rng.normal(size=n)
        gain = slope * loss + of_index * index + rng.normal(size=n) + regime_step * step
        out += [account.Row(regime, k, *row, 0) for k, row in enumerate(zip(loss, index, gain))]
    return out


def test_with_one_regime_the_correlation_is_spearmans():
    rng = np.random.default_rng(0)
    x, y = rng.normal(size=30), rng.integers(0, 6, 30).astype(float)
    one = np.zeros(30)
    assert account.correlation(x, y, one) == pytest.approx(stats.spearmanr(x, y).statistic)


def test_a_loss_that_ranks_the_gain_is_seen_and_so_is_that_it_beats_the_index():
    found = account.tests(rows(1, slope=0.8), alpha=0.05, draws=2000)
    assert found["rank"]["supported"] and found["better"]["supported"]
    assert found["rank"]["ci95"][0] < found["rank"]["value"] < found["rank"]["ci95"][1]


def test_a_difference_between_regimes_alone_is_not_an_association():
    apart = rows(2, slope=0.0, regime_step=5.0)
    assert stats.spearmanr([r.loss for r in apart], [r.gain for r in apart]).statistic > 0.7
    assert not account.tests(apart, alpha=0.05, draws=2000)["rank"]["supported"]


def test_an_index_that_ranks_as_well_is_not_beaten():
    found = account.tests(rows(3, slope=0.8, of_index=0.8), alpha=0.05, draws=2000)
    assert found["rank"]["supported"] and not found["better"]["supported"]


def test_against_an_index_that_never_varies_nothing_is_shown():
    found = account.tests([r._replace(index=0.02) for r in rows(1, slope=0.8)], alpha=0.05, draws=2000)
    assert found["rank"]["supported"]
    assert math.isnan(found["better"]["value"]) and found["better"]["p"] == 1.0 and not found["better"]["supported"]


def test_without_an_association_the_permutation_rejects_at_its_level():
    rng, regime = np.random.default_rng(4), np.repeat([0, 1], 15)
    ps = [account.permutation_p(rng.normal(size=30), rng.normal(size=30), regime, rng, 400) for _ in range(300)]
    assert np.mean(np.array(ps) < 0.1) == pytest.approx(0.1, abs=0.05)


def test_the_pilot_on_the_laptop_gives_a_row_per_schedule_with_means_over_the_decisions():
    plan = {"regimes": [{**r, "schedules": [{"k": k} for k in range(6)]} for r in PREDICTIONS["live_regimes"]]}
    got = account.logged(plan, LAPTOP_PILOT)
    assert len(got) == 18 and len({r.regime for r in got}) == 3
    rec = json.loads((LAPTOP_PILOT / "w2_s0.2" / "schedule3" / "A3.json").read_text(encoding="utf-8"))
    known = [d["loss"] for d in rec["decisions"] if math.isfinite(d["loss"])]
    row = next(r for r in got if r.regime == "w2 s0.2" and r.k == 3)
    assert row.loss == pytest.approx(np.mean(known)) and row.without_loss == len(rec["decisions"]) - len(known) == 5
    assert row.gain == pytest.approx(-0.671, abs=5e-4)


def test_a_schedule_without_both_runs_is_left_out(tmp_path):
    plan = hosted.pilot_plan(PREDICTIONS)
    assert account.logged(plan, tmp_path) == []


def test_the_table_has_a_line_per_claim():
    text = account.table(account.tests(rows(5, slope=0.8), alpha=0.05, draws=500))
    assert len(text) == 4 and all(claim in line for claim, line in zip(account.CLAIMS.values(), text[2:]))
