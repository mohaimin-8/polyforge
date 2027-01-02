"""The log of the GPU test, and what the notes on H10 and H12 say of it, quote the record as it is."""

from __future__ import annotations

import statistics
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cells_recount as again  # noqa: E402

GPU, NOTES = HERE.parent / "gpu", HERE.parents[1] / "research" / "registration"
FORMS = ("batches", "steps", "forgets", "static")


def text(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


LOG = text(GPU / "DEVIATIONS_GPU.md")
PLANTS = text(HERE / "PLANTS.md")


@pytest.fixture(scope="module")
def test() -> again.Test:
    return again.gpu(GPU / "runs", GPU / "cells.json")


def errors(cells: list[again.Cell]) -> list[str]:
    return [f"{again.agreement(cells, form)[0]:.1%}" for form in FORMS]


def test_the_cells_in_which_nobody_was_on_time(test):
    nobody = [n for n, c in test.cells.items() if not any(c.measured)]
    assert nobody == [2, 16] and "In cells 2 and 16 no request was on time in either session." in LOG
    assert all(test.cells[n].predicted[f] == 0.0 for n in nobody for f in ("batches", "steps"))

    batches, steps, forgets, _ = errors([c for n, c in test.cells.items() if n not in nobody])
    assert f"the median errors are {batches} and {steps}, and {forgets} for `forgets`" in LOG


def test_which_way_every_form_errs(test):
    apart = {f: [c.predicted[f] - statistics.fmean(c.measured) for c in test.cells.values()] for f in FORMS}
    more = {f: sum(x > 0 for x in apart[f]) for f in FORMS}

    assert f"in {more['steps']} of the 20 cells, {statistics.fmean(apart['steps']):.2f} on average" in LOG
    assert more["forgets"] == 20 and f"`forgets` does in all 20, by {statistics.fmean(apart['forgets']):.2f}." in LOG
    assert f"and promises too little in {sum(x < 0 for x in apart['static'])} of 20 cells" in LOG
    assert f"`static` misses by {errors(list(test.cells.values()))[3]}" in LOG


def test_the_cells_in_which_few_were_on_time(test):
    few = [c for c in test.cells.values() if 0.0 < statistics.fmean(c.measured) < 0.3]
    batches, steps, *_ = errors(few)
    assert len(few) == 4 and f"`batches` misses by a median {batches} and `steps` by {steps}" in LOG


def test_the_two_machines():
    first, second = (again.read_json(GPU / "runs" / f"session{s}" / "mid" / "parameters.json")["pools"]["1"]
                     for s in (0, 1))
    assert f"took {first['l0_s']:.2f} s in session 0 and {second['l0_s']:.2f} s in session 1" in LOG
    assert f"answered {first['capacity_rps']:.1f} requests a second in the one and {second['capacity_rps']:.1f}" in LOG


def test_what_is_said_of_the_plants_is_what_their_report_says():
    row = {plant: PLANTS.split(f"| `{plant}` |")[1].split("| `")[0].split(" | ") for plant in ("H10", "H12")}
    missed = {plant: cells[1].split()[0] for plant, cells in row.items()}
    assert row["H12"][4] == "0 of 20" and all(cells[5].startswith("yes") for cells in row.values())
    said = f"H10's plant misses these cells by a median {missed['H10']}, and the plant of H12 and of H10's check by "
    assert said + f"{missed['H12']}, never upwards" in LOG
    assert f"by a median {missed['H10']}" in text(NOTES / "MEMORY_NOTES.md")
    assert f"by a median {missed['H12']}" in text(NOTES / "QUEUE_NOTES.md")


def test_the_notes_on_the_campaigns_give_the_scorers_numbers(test):
    batches, steps, forgets, _ = errors(list(test.cells.values()))
    assert f"missed the measured attainment by a median {batches}," in text(NOTES / "QUEUE_NOTES.md")
    memory = text(NOTES / "MEMORY_NOTES.md")
    assert f"of 20 cells by a median {steps}," in memory
    assert f"**Without its memory the same law failed** ({forgets})." in memory


def test_how_full_the_replicas_were():
    """Requests per 10 s step and replica after the warm-up, and how far the plants' law is from the measured speeds."""
    design, means = again.read_json(GPU / "cells.json"), []
    steps = (design["duration_s"] - design["warmup_s"]) / 10
    for cell in design["cells"]:
        for session in (0, 1):
            rows = again.read_rows(GPU / "runs" / f"session{session}" / cell["tier"] / f"cell{cell['cell']:02d}.csv.gz")
            means.append(sum(float(r["due_s"]) >= design["warmup_s"] for r in rows) / steps / cell["replicas"])
    memory = text(NOTES / "MEMORY_NOTES.md")
    assert f"A replica got {min(means):.0f} to {max(means):.0f} requests in a step there" in memory

    shares = [PLANTS.split(f"| {k} | ")[1].split(" | ")[2].split(" |")[0].split(" to ") for k in (4, 8, 16)]
    low, high = (f([int(x.rstrip("%")) for share in shares for x in share]) for f in (min, max))
    assert f"with 4 to 16 requests in service {low}% to {high}% as fast as it was measured" in memory
