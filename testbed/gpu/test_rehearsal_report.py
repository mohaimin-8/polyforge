"""The rehearsal's report: what it takes from the session's record, and the choices it is there to support."""

from __future__ import annotations

import numpy as np
import pytest

import gpu_cells
import gpu_fit
import gpu_score
import rehearsal_report as rr

TARGETS = {"rank_correlation_min": 0.8, "median_abs_pct_error_max": 0.25}


def straight(loads: tuple[float, float], n: int = 200) -> list[rr.Made]:
    """Cells whose attainment falls from 1 to 0.2 over the range, and falls with the latency factor too."""
    share = np.linspace(0, 1, n, endpoint=False)
    return [rr.Made(loads[0] + s * (loads[1] - loads[0]),
                    tuple(float(np.clip((1 - 0.8 * s) * (1.5 - f / 2), 0, 1)) for f in rr.FACTORS),
                    {"steps": 1 - 0.8 * s, "forgets": 1.0, "static": 0.2 + 0.8 * s}) for s in share]


def test_target_is_three_lone_requests_at_the_mid_tier():
    alone = rr.folders("mid")[1]["pools"]["1"]["l0_s"]
    assert rr.target_s() == pytest.approx(3 * alone)
    assert 1.7 < alone < 1.9


def test_a_made_cell_is_the_same_every_time_and_worse_when_the_cards_are_slower():
    days, windows = gpu_cells.streams()
    lengths = gpu_fit.read_lengths(rr.PLACE / "session0" / "lengths.csv.gz")
    first, again = (rr.made_cell(3, days, windows, lengths, 5.34) for _ in range(2))
    assert first == again
    assert rr.WIDE[0] <= first.load < rr.WIDE[1]
    assert list(first.attained) == sorted(first.attained, reverse=True)
    assert set(first.others) == {"steps", "forgets", "static"} and all(0 <= x <= 1 for x in first.others.values())


def test_spread_counts_only_the_cells_of_the_range():
    made = straight((0.4, 0.8)) + [rr.Made(1.2, (0.0,) * len(rr.FACTORS), {})] * 5
    inside, wide = rr.spread(made, (0.4, 0.8)), rr.spread(made, (0.4, 1.3))
    assert (inside["cells"], inside["below"]) == (200, 0.0)
    assert (wide["cells"], wide["below"]) == (205, pytest.approx(5 / 205))
    assert inside["quartiles"][1] == pytest.approx(0.6, abs=0.01)


def test_a_right_form_passes_when_the_cards_do_as_predicted_and_a_wrong_one_never():
    made = straight((0.4, 0.8))
    alike = rr.passes(made, (0.4, 0.8), np.zeros(10), TARGETS, tests=50)
    assert alike == {"batches": 1.0, "steps": 1.0, "forgets": 0.0, "static": 0.0}
    assert rr.passes(made, (0.4, 0.8), np.full(10, 0.6), TARGETS, tests=50)["batches"] < 0.6


def test_latency_ratios_are_measured_over_predicted():
    cells = {n: {"measured": {"mean_latency_s": m}, "batches": {"mean_latency_s": p}}
             for n, (m, p) in enumerate(((2.0, 1.0), (3.0, 3.0)))}
    assert rr.latency_ratios(cells) == pytest.approx([np.log(2), 0.0])


def test_the_cells_of_the_rehearsal_are_the_first_design_s():
    made_up, ran = (gpu_score.read_json(rr.PLACE / name) for name in ("cells.json", "ran.json"))
    own = {c["cell"]: c for c in made_up["cells"]}
    assert made_up["rehearsal"] and len(ran["cells"]) == 10
    assert all(own[c["cell"]] == c for c in ran["cells"])
    assert {k: v for k, v in ran.items() if k not in ("cells", "sessions")} == {
        k: v for k, v in made_up.items() if k not in ("cells", "sessions")}


def test_the_test_draws_from_the_range_that_the_report_chose():
    assert gpu_cells.LOAD == rr.CHOSEN
    assert gpu_cells.SLO_S == round(rr.target_s(), 2)
