"""H12's scorer on made-up runs: every number of its tables against the same number worked out here."""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "analysis"), str(HERE.parent / "plant2")]
import queue_campaign as campaign  # noqa: E402
import queue_design  # noqa: E402
import queue_score as scorer  # noqa: E402
import queue_tuning as tuning  # noqa: E402

NAMES = ["pop002", "pop005", "pop011", "pop014", "pop017", "pop020"]
LOADS = [tuning.name_of(x) for x in tuning.LOADS]
CHOSEN = {s: {arm: {"config": 3, "tuning_J": 0.4, "params": {**tuning.configurations()[3], "headroom": 1.0 + i / 10}}
              for i, arm in enumerate(tuning.ARMS)} for s in LOADS}
DESIGN = queue_design.design(CHOSEN)
DRAW = {"round": 35_000_000, "round_due_utc": "u", "t0": "t", "commit": "0123456789"}


@pytest.fixture
def runs(monkeypatch) -> pd.DataFrame:
    """Made-up runs of every arm at every load: the more load, the more the planners that do not see lose."""
    monkeypatch.setattr(campaign.h9.knobs.protocol, "pick_workloads", lambda split, n=None: NAMES)
    rng, rows = np.random.default_rng(0), pd.DataFrame(campaign.h10.explored_jobs(DESIGN))
    place = rows.arm.map({arm: i for i, arm in enumerate((*reversed(tuning.ARMS), campaign.h10.STATIC))})
    load = rows.setting.map(dict(zip(LOADS, tuning.LOADS)))
    rows = rows.assign(J=0.3 + 0.002 * place * load + rng.normal(0, 0.003, len(rows)), error="")
    planner, sighted = rows.arm != campaign.h10.STATIC, rows.arm.isin([scorer.AHEAD, scorer.SEES])
    for k in ("waits", "queue", "refused", "several"):
        rows[k] = np.where(planner, rng.uniform(0, 1, len(rows)), np.nan)
    return rows.assign(turned=np.where(sighted, rng.uniform(0, 1, len(rows)), np.nan))


def column(runs: pd.DataFrame, load: str, arm: str, name: str = "J") -> pd.Series:
    of = runs[(runs.setting == load) & (runs.arm == arm)]
    return of.set_index("workload")[name].sort_index()


def test_the_design_has_every_planner_as_tuned_and_the_fixed_plan_at_every_load():
    assert list(DESIGN["settings"]) == LOADS
    for (name, of), load in zip(DESIGN["settings"].items(), tuning.LOADS):
        assert of["load"] == load and list(of["arms"]) == [*tuning.ARMS, campaign.h10.STATIC]
        assert all(of["arms"][arm] == CHOSEN[name][arm]["params"] for arm in tuning.ARMS)
    with pytest.raises(SystemExit, match="every planner at every load"):
        queue_design.design({LOADS[0]: CHOSEN[LOADS[0]]})


def test_every_sum_of_a_test_names_arms_and_loads_of_the_design():
    for name, test in DESIGN["tests"].items():
        assert name.startswith("H12") and test["measure"] == "J" and test["contrasts"]
        for contrast in test["contrasts"]:
            assert all(arm in DESIGN["settings"][load]["arms"] for load, arms in contrast.items() for arm in arms)


@pytest.mark.parametrize("pair", scorer.PAIRS)
def test_what_a_difference_costs_is_the_mean_over_the_workloads(runs, pair):
    by = scorer.worth(runs, pair)
    for load in LOADS:
        more, less = column(runs, load, pair.more), column(runs, load, pair.less)
        row = by.loc[load]
        assert row.percent == pytest.approx(100 * (more.mean() / less.mean() - 1))
        assert row.low <= row.percent <= row.high and row.worse == (more > less).sum() and row.workloads == len(NAMES)


def test_the_report_holds_the_tests_the_tables_and_no_empty_number(runs):
    before, after = scorer.explored(runs, DESIGN), scorer.report(runs, DESIGN, DRAW)
    for text in (before, after):
        assert f"{len(runs)} runs, 0 failed" in text and not re.search(r"\bnan\b", text)
        assert "J(fresh) − 2 J(ahead) + J(sees)" in text and "| `load 16` |" in text and "| both |" not in text
        for load in LOADS:
            means = " | ".join(f"{column(runs, load, arm).mean():.4f}" for arm in scorer.NAMES)
            assert f"| {load} | {means} |" in text
            assert f"| {load} | 1.00 | 1.10 | 1.20 | 1.30 | 1.40 |" in text
    assert "drand round 35,000,000" in after and "Holm's strictest threshold" in before


def test_the_plant_table_has_the_turned_plans_of_the_two_that_differ_in_sight_alone(runs):
    rows = [line for line in scorer.plant_table(runs) if line.startswith("| load 4 ")]
    turned = column(runs, "load 4", scorer.SEES, "turned").mean()
    assert len(rows) == len(tuning.ARMS) and [row.endswith("| — |") for row in rows] == [True] * 3 + [False] * 2
    assert rows[-1].endswith(f"| {100 * turned:.1f}% |")


def test_where_the_loss_lies_is_a_rank_correlation_over_the_workloads(runs):
    loss = column(runs, "load 8", scorer.AHEAD) / column(runs, "load 8", scorer.SEES)
    of = column(runs, "load 8", scorer.SEES, "waits")
    assert scorer.where(runs).loc["load 8", "waits"] == pytest.approx(stats.spearmanr(loss, of).statistic)


def test_a_test_over_two_loads_names_both(runs):
    growth = {"measure": "J", "claim": "more with more load", "contrasts": [
        {"load 16": {scorer.AHEAD: 1, scorer.SEES: -1}, "load 1": {scorer.AHEAD: -1, scorer.SEES: 1}}]}
    table = scorer.test_table(scorer.h9.score(runs, {**DESIGN, "tests": {"H12x": growth}}))
    assert table[2].startswith("| **H12x** | `load 16`, `load 1` | more with more load |") and table[-1] == ""


def test_runs_that_are_not_the_designs_are_refused(tmp_path, monkeypatch, runs):
    monkeypatch.setattr(campaign, "load_design", lambda: DESIGN)
    campaign.h9.knobs.write_csv(runs.iloc[1:], tmp_path / campaign.h9.RUNS)
    with pytest.raises(SystemExit, match="not the ones"):
        scorer.main(["--explored", str(tmp_path)])
    campaign.h9.knobs.write_csv(runs, tmp_path / campaign.h9.RUNS)
    assert scorer.main(["--explored", str(tmp_path)]) == 0
    assert (tmp_path / scorer.EXPLORED).read_text(encoding="utf-8").startswith("# H12 before its protocol")


def test_a_failed_run_takes_its_workload_out_of_the_tests_that_need_it(runs):
    hit = (runs.arm == scorer.AHEAD) & (runs.setting == "load 16") & (runs.workload == NAMES[0])
    broken = runs.assign(J=runs.J.where(~hit, math.nan), error=runs.error.where(~hit, "ValueError: x"))
    assert scorer.h9.score(broken, DESIGN)["H12a"]["left_out"] == 1
    assert f"Over the {len(NAMES) - 1} workloads in which no run failed" in "\n".join(scorer.readings(broken, DESIGN))
