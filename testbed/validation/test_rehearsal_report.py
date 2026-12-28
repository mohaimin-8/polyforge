"""The rehearsals' table: what the committed runs and predictions give."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import rehearsal_report as report  # noqa: E402

SLO_MS = 26_215.523


def test_every_run_is_listed_and_the_committed_table_follows_from_the_data():
    text = report.report(report.FOLDER, SLO_MS)
    assert text == (report.FOLDER / "REHEARSAL.md").read_text(encoding="utf-8")
    assert text.count("| cell") == 10 and text.count("| no |") == 3


def test_both_shapes_of_a_prediction_file_are_read():
    second = report.FOLDER / "second"
    line, crowd = (report.attainments(second / f) for f in ("predictions.json", "predictions_crowd.json"))
    assert len(line) == 20 and set(crowd) == {0, 3, 4, 5} and all(0 <= v <= 1 for v in {**line, **crowd}.values())
