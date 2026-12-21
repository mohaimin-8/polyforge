"""The dose-response report counts every logged decision, not only the ones Theorem 1 applies to."""

from pathlib import Path

import pandas as pd

import dose_response_pilot as wp4

HERE = Path(__file__).resolve().parent


def _theorem_line(text: str) -> str:
    return next(line for line in text.splitlines() if line.startswith("Theorem 1"))


def test_the_report_states_how_many_logged_decisions_the_theorem_covers():
    """The pilot logged 480,000 decisions and the theorem applies to 456,876 of them; a line that
    gave only the second as 'over all logged decisions' was read as 'held on all 456,876 logged'."""
    runs = pd.read_csv(HERE / "data" / "dose_response_runs.csv.gz", float_precision="round_trip")
    line = _theorem_line(wp4.report(runs))
    assert f"all {int(runs.decisions.sum()):,} logged decisions" in line
    assert f"to {int(runs.theorem_applies.sum()):,}, {int(runs.theorem_violations.sum())} violations" in line
    assert runs.theorem_applies.sum() < runs.decisions.sum()
    assert line == _theorem_line((HERE / "DOSE_RESPONSE_PILOT.md").read_text(encoding="utf-8"))


def test_a_slope_names_the_widths_it_leaves_out():
    """The log-log slope is fitted over the widths where the quantity is positive. For kappa 0.5 and 1
    the gain is negative at widths 1 and 2 and positive from 4: a bare slope fitted on 4 to 16 hid the
    sign change, the table's largest width effect."""
    assert wp4.slope_cell([1, 2, 4, 8], [1.0, 2.0, 4.0, 8.0]) == "1.00"
    x, y = [1, 2, 4, 8, 16], [-0.0039, -0.0003, 0.0061, 0.0085, 0.0091]
    cell = wp4.slope_cell(x, y)
    assert cell == f"{wp4.slope(x, y):.2f}; widths 1, 2 left out (gain <= 0)"
    assert wp4.slope_cell([1, 2], [-1.0, 2.0]) == "n/a (one positive width)"
    runs = pd.read_csv(HERE / "data" / "dose_response_runs.csv.gz", float_precision="round_trip")
    rows = {line.split("|")[1].strip(): line for line in wp4.report(runs).splitlines()
            if line.startswith("| ") and line.count("|") == 5}
    assert "widths 1, 2 left out" in rows["0.5"] and "widths 1, 2 left out" in rows["1"]
    assert "width 1 left out" in rows["0.25"] and "left out" not in rows["0"] and "left out" not in rows["2"]
