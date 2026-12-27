"""The hosted pilot's report, on records that the twin itself made up."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "hvpa"), str(HERE.parents[1] / "research" / "registration")]

import campaign  # noqa: E402
import pilot_report as pr  # noqa: E402
from test_campaign import write  # noqa: E402

PREDICTIONS = campaign.read(campaign.PREDICTIONS)
DESIGN = {"draft": True, "alpha": 0.05, "schedules": 24, "tests": {
    "dearer": {"claim": "the per-knob planner costs more", "regimes": ["w1 s0.05", "w2 s0.05"],
               "sums": [{"A3": 1, "A4": -1}]},
    "cheaper": {"claim": "the pair on CPU costs less", "regimes": ["w1 s0.05"], "sums": [{"A1": -1, "A4": 1}]}}}


def runs(shift: dict[str, float], schedules: int = 12) -> pd.DataFrame:
    """Every arm costs 1 and its shift, and every schedule something of its own."""
    rng = np.random.default_rng(7)
    own = {(s, k): rng.normal(0, 0.05) for s in ("w1 s0.05", "w2 s0.05") for k in range(schedules)}
    return pd.DataFrame([{"setting": s, "workload": k, "arm": arm, "J": 1 + of + own[s, k]}
                         for s, k in own for arm, of in shift.items()])


def test_the_difference_between_live_and_twin_is_split_into_its_mean_and_scatter() -> None:
    twin = runs(dict.fromkeys(campaign.NAMES, 0.0), schedules=2)
    live = twin.assign(J=twin.J + twin.arm.map({"A4": 0.3, "A3": 0.1, "A1": 0.0, "A2": 0.0})
                       + np.where(twin.workload == 0, 0.01, -0.01))
    mean, scatter = pr.differences(live, twin)
    assert mean.loc["w2 s0.05", "A4"] == pytest.approx(0.3) and mean.loc["w1 s0.05", "A1"] == pytest.approx(0.0)
    assert np.abs(scatter) == pytest.approx(np.full((4, 4), 0.01 * np.sqrt(2)))


def test_the_power_follows_the_share_of_the_pilots_difference() -> None:
    twin = runs(dict.fromkeys(campaign.NAMES, 0.0))
    mean = pd.DataFrame({"A4": 0.0, "A3": 0.5, "A1": 0.5, "A2": 0.0}, index=["w1 s0.05", "w2 s0.05"])
    scatter = np.random.default_rng(2).normal(0, 0.05, (6, 4))
    whole, none = (pr.power(DESIGN, twin, mean, scatter, share, campaigns=40) for share in (1.0, 0.0))
    assert whole == {"dearer": 1.0, "cheaper": 0.0} and none["dearer"] < 0.3


def test_the_report_on_the_twins_own_runs_finds_no_difference(tmp_path: Path) -> None:
    plan = campaign.read(pr.PLAN)
    short = {**plan, "regimes": plan["regimes"][:2]}
    twin = pr.twin_table(pr.jobs_of(short), PREDICTIONS, workers=2)
    by_name = {campaign.regime_name(r): r for r in short["regimes"]}
    for r in twin.itertuples():
        write(tmp_path / "runs", by_name[r.setting], r.workload, r.arm, r.J, loss=0.1, index=0.02)
    text = pr.report(short, tmp_path / "runs", {**DESIGN, "tests": {}}, PREDICTIONS, workers=2)
    assert "16 of 16 planned runs are measurements" in text and "The design has no claims yet." in text
    lines = [line for line in text.splitlines() if line.startswith("- against")]
    assert len(lines) == 3 and all("schedules +1.00, the same sign in 4" in line for line in lines)


def test_a_made_up_campaign_is_balanced_like_the_real_one_and_shares_no_seed_with_the_pilot() -> None:
    jobs = pr.new_demands(PREDICTIONS, 24)
    assert len(jobs) == len({(j.width, j.sigma, j.k, j.arm) for j in jobs}) == 9 * 24 * 4
    assert min(j.seed for j in jobs) >= pr.FIRST_SEED > max(j.seed for j in pr.jobs_of(campaign.read(pr.PLAN)))
    assert len({(j.shape, j.k % 12) for j in jobs if (j.width, j.sigma) == (1, 0.05)}) == 12
