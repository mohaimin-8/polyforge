"""The GPU cells: their draw, and the schedules a session makes from it."""

from __future__ import annotations

from collections import Counter

import numpy as np
import pytest

import gpu_cells
import gpu_load

DAY_BINS = 8640
PROMPTS = 6000
POOLS = {"1": {"capacity_rps": 6.0}, "2": {"capacity_rps": 5.5}}


@pytest.fixture(scope="module")
def days() -> dict:
    rng = np.random.default_rng(5)
    return {s: rng.poisson(rate, (3, DAY_BINS)) for s, rate in zip(gpu_cells.STREAMS, (40.0, 15.0, 2.0))}


@pytest.fixture(scope="module")
def design(days) -> dict:
    return gpu_cells.draw(gpu_cells.REHEARSAL_MASTER, days, dict.fromkeys(gpu_cells.STREAMS, [3, 40, 200]))


def test_the_hypercube_has_one_load_per_stratum_and_even_levels(design):
    cells, (low, high) = design["cells"], gpu_cells.LOAD
    strata = sorted(int((c["load"] - low) / (high - low) * len(cells)) for c in cells)
    assert strata == list(range(gpu_cells.N))
    assert sorted(Counter((c["tier"], c["replicas"]) for c in cells).values()) == [6, 7, 7]
    assert sorted(Counter(c["stream"] for c in cells).values()) == [6, 7, 7]
    assert design["rehearsal"] is True and all(c["window"] in (3, 40, 200) for c in cells)


def test_every_session_runs_every_cell_once_and_the_models_take_turns(design):
    first, second = design["sessions"]
    assert [t for t, _ in first] == ["mid", "large"] == [t for t, _ in second][::-1]
    for one in (first, second):
        assert sorted(k for _, own in one for k in own) == list(range(gpu_cells.N))


def test_a_schedule_holds_the_cells_load_in_order_with_prompts_the_loops_did_not_use(design, days, tmp_path):
    own = [c for c in design["cells"] if c["tier"] == "mid"]
    said = gpu_cells.write_schedules(design, own, POOLS, PROMPTS, days, tmp_path)
    for c in own:
        times, prompts = gpu_load.read_schedule(gpu_load.schedule_file(tmp_path, c["cell"]))
        capacity = POOLS[str(c["replicas"])]["capacity_rps"] * c["replicas"]
        assert len(times) == said[f"cell{c['cell']:02d}"]["requests"] == round(c["load"] * capacity * 600)
        assert times == sorted(times) and 0 <= times[0] and times[-1] <= 600
        assert gpu_load.CALIBRATION_PROMPTS <= min(prompts) and max(prompts) < PROMPTS
        assert len(set(prompts)) == min(len(prompts), PROMPTS - gpu_load.CALIBRATION_PROMPTS)


def test_the_same_pools_get_the_same_schedules_to_the_last_byte(design, days, tmp_path):
    own = [c for c in design["cells"] if c["tier"] == "mid"][:2]
    for name in "ab":
        gpu_cells.write_schedules(design, own, POOLS, PROMPTS, days, tmp_path / name)
    for c in own:
        a, b = (gpu_load.schedule_file(tmp_path / name, c["cell"]).read_bytes() for name in "ab")
        assert a == b


def test_the_cells_are_drawn_once(tmp_path, monkeypatch, days, capsys):
    windows = dict.fromkeys(gpu_cells.STREAMS, [3])
    monkeypatch.setattr(gpu_cells, "streams", lambda: (days, windows))
    out = tmp_path / "r" / "cells.json"
    assert gpu_cells.main(["--out", str(out)]) == 0 and out.exists()
    with pytest.raises(SystemExit, match="drawn once"):
        gpu_cells.main(["--out", str(out)])


def test_the_repositorys_streams_have_whole_days_and_evaluation_windows():
    days, windows = gpu_cells.streams()
    assert set(days) == set(windows) == set(gpu_cells.STREAMS)
    assert all(d.shape[1] == DAY_BINS and len(windows[s]) > 0 for s, d in days.items())
