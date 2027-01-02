"""REFUSAL's record, computed a second time from PREREG_REFUSAL.md's own words, without its runner or its scorer.

The contrasts below are typed from the protocol's section 4, the seeds follow its section 3, and J_L is the formula of
PREREG_LEVEL.md's section 2. So a slip in `refusal_campaign.py` or `analysis_refusal.py` would show as a difference
from `RESULTS_REFUSAL.md`. The Wilcoxon p is counted out here instead of taken from a library. In three of the twenty
contrasts three design points do not differ at all. The library then takes a normal approximation, and its p is the
larger one. All this was written after the record, so it can find a mistake in it, but it is not blind.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats

HERE = Path(__file__).resolve().parent
RUNS = HERE.parents[1] / "eval" / "results"
SETS = {"M": ("matrix_refusal", 36), "R": ("matrix_refusal_mono", 36), "L": ("matrix_refusal_lag", 36),
        "O": ("matrix_refusal_heldout", 12)}
POINT = ["workload", "tenant_mix", "cluster_size"]
Cell = tuple[str, str]
JOINT, SEPARATE = ("light", "jcac_level"), ("light", "jcac_level_decoupled")
REPLICAS_FIRST, TIER_FIRST = ("light", "jcac_level_replicas_first"), ("light", "jcac_level_tier_first")
KEEPER_JOINT, KEEPER_SEPARATE = ("light", "jcac_level_ratchet"), ("light", "jcac_level_ratchet_decoupled")
FULL_JOINT, FULL_SEPARATE = ("full", "jcac_level"), ("full", "jcac_level_decoupled")
CELLS = {JOINT, SEPARATE, REPLICAS_FIRST, TIER_FIRST, KEEPER_JOINT, KEEPER_SEPARATE, FULL_JOINT, FULL_SEPARATE}

CONTRASTS: dict[str, dict[Cell, float]] = {
    "1": {JOINT: 1.0, SEPARATE: -1.0},
    "2": {JOINT: 1.0, SEPARATE: -1.0, FULL_JOINT: -1.0, FULL_SEPARATE: 1.0},
    "3": {JOINT: 1.0, SEPARATE: -1.0, KEEPER_JOINT: -1.0, KEEPER_SEPARATE: 1.0},
    "4": {REPLICAS_FIRST: 1.0, JOINT: -0.5, SEPARATE: -0.5},
    "5": {REPLICAS_FIRST: 1.0, TIER_FIRST: -1.0},
}


@pytest.fixture(scope="module")
def runs() -> dict[str, pd.DataFrame]:
    return {key: with_objective(pd.read_csv(RUNS / f"metrics_{name}.csv.gz", float_precision="round_trip"))
            for key, (name, _) in SETS.items()}


@pytest.fixture(scope="module")
def draw() -> dict:
    return json.loads((HERE / "REFUSAL_DRAW.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def recorded() -> dict[str, list[str]]:
    lines = (HERE / "RESULTS_REFUSAL.md").read_text(encoding="utf-8").splitlines()
    rows = [[c.strip() for c in line.strip("|").split(" | ")] for line in lines if line.startswith("| **RO-")]
    return {row[0].strip("*").removeprefix("RO-"): row[1:] for row in rows}


def with_objective(of: pd.DataFrame) -> pd.DataFrame:
    """J_L = (cost + refused requests x 1e-4) / (steps x 8) / 0.01 + 2 violation + 0.5 (1 - Jain)."""
    served = of.total_cost_usd / of.cost_per_served_request
    refused = served * of.shed_request_share / (1 - of.shed_request_share)
    return of.assign(J_L=(of.total_cost_usd + refused * 1e-4) / (of.steps * 8) / 0.01 + 2 * of.mean_violation
                     + 0.5 * (1 - of.mean_jain), cell=list(zip(of.plant, of.system)))


def differences(of: pd.DataFrame, contrast: dict[Cell, float]) -> np.ndarray:
    """Per design point, the contrast between the cells' J_L, each the mean over its five repetitions."""
    mean = of.groupby([*POINT, "cell"]).J_L.mean().unstack("cell")
    return sum(weight * mean[cell] for cell, weight in contrast.items()).to_numpy()


def counted_p(x: np.ndarray) -> float:
    """One-sided Wilcoxon signed-rank test that x lies below 0: the share of all 2^n sign patterns whose positive
    ranks add up to no more than they do here. Differences of zero are left out."""
    x = x[x != 0]
    assert len(set(np.abs(x))) == len(x)
    ranks = stats.rankdata(np.abs(x)).astype(int)
    ways = [1] + [0] * int(ranks.sum())
    for rank in ranks:
        ways = [w + (ways[i - rank] if i >= rank else 0) for i, w in enumerate(ways)]
    return sum(ways[:int(ranks[x > 0].sum()) + 1]) / 2 ** len(x)


def interval(x: np.ndarray) -> tuple[float, float]:
    """The middle 95% of the means of 10,000 samples drawn with replacement, by a seed of its own."""
    drawn = np.random.default_rng(1).choice(x, size=(10_000, len(x)))
    return tuple(np.percentile(drawn.mean(axis=1), (2.5, 97.5)))


def thresholds(p: dict[str, float]) -> tuple[dict[str, float], set[str]]:
    """Holm's threshold of every test at 0.05 for all together, and the tests it rejects."""
    order = sorted(p, key=p.get)
    at = {name: 0.05 / (len(order) - place) for place, name in enumerate(order)}
    fails = [place for place, name in enumerate(order) if p[name] > at[name]]
    return at, set(order[:fails[0]] if fails else order)


def test_the_draw_follows_from_the_protocol_and_the_time(draw: dict) -> None:
    digest = hashlib.sha256((HERE / "PREREG_REFUSAL.md").read_bytes()).hexdigest()
    assert draw["protocol_sha256"] == digest
    assert hashlib.sha256(bytes.fromhex(draw["signature"])).hexdigest() == draw["randomness"]
    assert hashlib.sha256(bytes.fromhex(digest + draw["randomness"])).hexdigest() == draw["master_seed"]
    earliest = datetime.fromisoformat(draw["t0"]) + timedelta(minutes=30)
    due = draw["genesis_time"] + (draw["round"] - 1) * draw["period"]
    assert due - draw["period"] < earliest.timestamp() <= due


@pytest.mark.parametrize("key", SETS)
def test_every_cell_ran_five_times_with_the_drawn_demand(key: str, runs: dict, draw: dict) -> None:
    of, (experiment, points) = runs[key], SETS[key]
    assert len(of) == points * 5 * 8 and not of.duplicated([*POINT, "cell", "rep"]).any()
    assert set(of.cell) == CELLS and set(of.rep) == set(range(5)) and len(of[POINT].drop_duplicates()) == points
    master = bytes.fromhex(draw["master_seed"])
    for row in of.itertuples():
        name = f"{experiment}|{row.workload}|{row.tenant_mix}|{row.cluster_size}|rep{row.rep}"
        first = hashlib.sha256(master + name.encode()).digest()[:8]
        assert row.seed == int.from_bytes(first, "big") % (2**31 - 1)


def test_the_twenty_verdicts_come_out_the_same(runs: dict, recorded: dict[str, list[str]]) -> None:
    x = {key + number: differences(runs[key], contrast) for key in SETS for number, contrast in CONTRASTS.items()}
    p = {name: counted_p(values) for name, values in x.items()}
    assert set(recorded) == set(x) and len(x) == 20
    at, rejected = thresholds({name: float(row[-3]) for name, row in recorded.items()})
    assert rejected == thresholds(p)[1]
    for name, (*_, points, mean, _, ci, _, p_raw, threshold, verdict) in recorded.items():
        low, high = interval(x[name])
        assert int(points) == SETS[name[0]][1] == len(x[name])
        assert mean == f"{x[name].mean():+.4f}"
        assert [float(end) for end in re.findall(r"[+-]\d\.\d+", ci)] == pytest.approx([low, high], abs=0.002)
        assert p[name] < float(p_raw) if (x[name] == 0).any() else p_raw == f"{p[name]:.3g}"
        assert threshold == f"{at[name]:.4f}"
        assert verdict == ("PASS" if name in rejected and high < 0 else "FAIL")


def test_the_verdicts_do_not_hang_on_the_rank_test(runs: dict, recorded: dict[str, list[str]]) -> None:
    """A one-sided t test on the same differences, with Holm's correction, supports the same claims."""
    p = {key + number: float(stats.ttest_1samp(differences(runs[key], contrast), 0, alternative="less").pvalue)
         for key in SETS for number, contrast in CONTRASTS.items()}
    assert thresholds(p)[1] == {name for name, row in recorded.items() if row[-1] == "PASS"}
