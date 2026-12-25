"""The width experiment again, refused requests light: same cells, same seeds, one change."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analysis_exploratory_width as section  # noqa: E402
import exploratory_width as reruns  # noqa: E402
from harness import sim_backend  # noqa: E402

CELL = {"system": "jcac_decoupled", "workload": "ai_cacheable", "tenant_mix": "uniform",
        "cluster_size": "small", "rep": 0}      # this cell refuses requests


def run_for(plant: str):
    found = [r for r in reruns.registered_runs(plant) if all(getattr(r, k) == v for k, v in CELL.items())]
    assert len(found) == 1
    return found[0]


@pytest.mark.parametrize("plant", reruns.PLANTS)
def test_every_registered_run_is_run_again_on_its_seed(plant):
    registered = section.registered()[plant]
    again = {(j.run.system, *(getattr(j.run, k) for k in reruns.CELL_KEYS)): j.run.seed
             for j in reruns.jobs(plant) if j.part == "refused"}
    assert again == {(r.system, *(getattr(r, k) for k in reruns.CELL_KEYS)): r.seed for r in registered.itertuples()}


@pytest.mark.parametrize("plant", reruns.PLANTS)
def test_the_change_is_the_only_change(plant):
    before = {j.run.run_id: j.run for j in reruns.jobs(plant) if j.part == "unchanged"}
    after = {j.run.run_id: j.run for j in reruns.jobs(plant) if j.part == "refused"}
    assert before and set(before) <= set(after)
    for run_id, run in before.items():
        assert dict(after[run_id].model_form) == {**dict(run.model_form), **dict(reruns.REFUSED_WORK)}
        assert after[run_id].seed == run.seed


def test_an_unchanged_run_replays_its_export_bit_for_bit():
    row = reruns.measure(reruns.Job("coupled", "unchanged", run_for("coupled")))
    ref = section.registered()["coupled"]
    for key, value in CELL.items():
        ref = ref[ref[key] == value]
    assert ref.iloc[0].tier_none_step_share > 0
    for metric in reruns.METRICS:
        if not pd.isna(ref.iloc[0][metric]):        # the disagreement counter: the tracked arms only
            assert row[metric] == ref.iloc[0][metric], metric


def test_the_change_cannot_reach_the_live_fitted_plant():
    run = run_for("live")
    assert dict(run.model_form)["wu_ai_scale"] == 0
    before, after = (sim_backend.execute(r)["metrics"] for r in (run, reruns.with_light_refusals(run)))
    assert {m: before[m] for m in reruns.METRICS} == {m: after[m] for m in reruns.METRICS}


def test_the_registered_readings_come_back_from_the_registered_runs():
    """RESULTS_WIDTH.md: all five predictions held."""
    held = section.readings(section.registered())
    assert set(held) == {"WD-H1", "WD-H2", "WD-H3", *(f"WD-H{n}[{p}]" for n in (4, 5)
                                                     for p in ("published", "coupled", "live"))}
    assert all(held.values())
