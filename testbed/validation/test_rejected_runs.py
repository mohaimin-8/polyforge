"""WP11c's rejected runs: read in their order, compared like the valid ones, every one of them named."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import rejected_runs as rr  # noqa: E402
from test_score_queue import write_run  # noqa: E402

BUSY = "the laptop was not quiet: Windows' programs kept 0.90 threads busy"
TRUE = {0: 0.2, 1: 0.4, 2: 0.6, 3: 0.8}


def write_record(folder: Path, attainment: float, problems: tuple[str, ...] = ()) -> None:
    write_run(folder, attainment, valid=not problems)
    (folder / "run.json").write_text(json.dumps({"valid": not problems, "problems": list(problems),
                                                 "ac_power": True, "ac_power_end": True}), encoding="utf-8")


@pytest.fixture
def campaign(tmp_path):
    """Four cells whose valid runs are what was predicted; cell 0's run 1 needed three attempts."""
    for cell, a in TRUE.items():
        for run in range(3):
            write_record(tmp_path / f"cell{cell:02d}" / f"run{run}", a)
    write_record(tmp_path / "cell00" / "replaced" / "run1.1", 0.05, (BUSY,))
    write_record(tmp_path / "cell00" / "replaced" / "run1.2", 0.10, (BUSY,))
    base = {"slo_ms": 9000.0, "scored_s": 480}
    predictions = {"predictions": [{"cell": c, **base, "attainment": a, "steps": {"attainment": a * 1.5}}
                                   for c, a in TRUE.items()]}
    return predictions, tmp_path


def test_the_attempts_of_a_run_are_read_in_their_order(campaign):
    predictions, runs = campaign
    own = [r for r in rr.read_records(runs, predictions) if (r.cell, r.run) == (0, 1)]
    assert [(r.attempt, r.valid, r.attainment) for r in own] == [(1, False, 0.05), (2, False, 0.10), (3, True, 0.2)]


def test_first_records_and_all_records_are_compared_like_the_valid_ones(campaign):
    predictions, runs = campaign
    records = rr.read_records(runs, predictions)
    found = {name: rr.compared(records, predictions, name) for name in rr.SETS}
    assert {name: x["records"] for name, x in found.items()} == {"valid": 12, "first": 12, "all": 14}
    assert found["valid"]["batches"]["pred"] == pytest.approx(found["valid"]["batches"]["obs"])
    assert found["first"]["batches"]["obs"][0] == pytest.approx((0.2 + 0.05 + 0.2) / 3)
    assert found["all"]["batches"]["obs"][0] == pytest.approx((0.2 + 0.05 + 0.10 + 0.2 + 0.2) / 5)
    assert found["valid"]["steps"]["mape_median"] == pytest.approx(0.5)


def test_the_yardstick_is_one_valid_run_against_the_mean_of_its_cell_s_others(tmp_path):
    for run, a in enumerate((0.40, 0.50, 0.60)):
        write_record(tmp_path / "cell00" / f"run{run}", a)
    predictions = {"predictions": [{"cell": 0, "slo_ms": 9000.0, "scored_s": 480, "attainment": 0.5}]}
    records = rr.read_records(tmp_path, predictions)
    assert sorted(rr.one_against_the_others(records)) == pytest.approx([0.0, 0.15 / 0.55, 0.15 / 0.45])


def test_the_report_names_every_rejected_record_and_its_reason(campaign):
    predictions, runs = campaign
    text = rr.report(rr.read_records(runs, predictions), predictions)
    assert "14 records, 12 valid and 2 rejected" in text
    assert f"| 0 | 1 | 1 | 0.050 | 0.200 | {BUSY} |" in text and f"| 0 | 1 | 2 | 0.100 | 0.200 | {BUSY} |" in text
    assert "| the valid runs (the registered test) | 12 | 0.0% | +1.00 | 50.0% | +1.00 |" in text


def test_a_cell_without_a_prediction_stops_the_report(campaign):
    predictions, runs = campaign
    write_record(runs / "cell07" / "run0", 0.5)
    with pytest.raises(KeyError):
        rr.read_records(runs, predictions)
