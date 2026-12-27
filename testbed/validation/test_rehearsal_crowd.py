"""The losing law's table: the committed numbers follow from the committed files."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cell_schedules as cs  # noqa: E402
import queue_fit  # noqa: E402
import rehearsal_crowd as crowd  # noqa: E402

TABLE = re.compile(r"^\| (first|second) \| (\d+) \| ([\d.]+) \| ([\d.]+) \|$", re.M)


def has_vectors() -> bool:
    """The prompts' vectors are made of a dataset that may not be redistributed."""
    try:
        return cs.wp6_meta_path().exists()
    except FileNotFoundError:
        return False


def committed() -> dict[tuple[str, int], tuple[float, float]]:
    text = (crowd.FOLDER / "REHEARSAL_CROWD.md").read_text(encoding="utf-8")
    return {(name, int(cell)): (float(tokens), float(value)) for name, cell, tokens, value in TABLE.findall(text)}


def test_the_table_has_every_measured_cell_with_its_prompts_mean_length():
    rows = committed()
    assert set(rows) == {(name, c) for name, cells in crowd.MEASURED.items() for c in cells}
    for (name, cell), (tokens, _) in rows.items():
        assert tokens == round(crowd.cell_tokens(name, cell), 1)
    assert "90.4 tokens" in (crowd.FOLDER / "REHEARSAL_CROWD.md").read_text(encoding="utf-8")
    assert round(crowd.calibration_tokens(), 1) == 90.4


def test_the_law_still_gives_what_decided_the_rule():
    used = json.loads((crowd.FOLDER / "second" / "predictions_crowd.json").read_text(encoding="utf-8"))
    rows = committed()
    assert {r["cell"]: round(r["attainment"], 3) for r in used} == {
        cell: value for (name, cell), (_, value) in rows.items() if name == "second"}


def test_a_requests_work_grows_with_its_own_prompt():
    fitted = json.loads((crowd.CALIBRATION / "parameters.json").read_text(encoding="utf-8"))
    plant = queue_fit.plant(fitted)
    table = [{"t": float(i), "tenant": "t00", "vector_row": i} for i in range(2)]
    fixed = {**fitted, "tiers": {t: {**p, "answers": [100]} for t, p in fitted["tiers"].items()}}
    short, long = crowd.own_sizes(table, {0: 10, 1: 410}, fixed, plant, np.random.default_rng(1))
    per_token = fitted["tiers"]["small"]["batch"]["per_prompt_s"]
    assert (long.size - short.size) * plant.tiers["small"].l0_s == pytest.approx(400 * per_token)


@pytest.mark.skipif(not has_vectors(), reason="the prompts' vectors are not in the repository")
def test_a_cell_computed_again_gives_the_committed_number():
    cell = next(c for c in crowd.cells("second") if c["cell"] == 3)
    assert round(crowd.attainment("second", cell), 3) == committed()[("second", 3)][1]
