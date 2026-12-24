"""The journal manuscript: its own tables, its figures' numbers, its abstract, its own words."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ABSTRACT_LIMIT = 250            # Journal of Systems and Software (README.md)
SHARED_LIMIT = 0.03             # ICEEICT 2027: one source must hold less than this share of the conference paper


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def assets():
    return load("journal_assets", HERE / "journal_assets.py")


def test_every_arm_row_adds_up_to_its_score(assets):
    rows = assets.arm_rows()

    assert len(rows) == 12
    for row in rows:
        printed = assets.composite(round(row["cost"], 3), round(row["violation"], 4), round(row["jain"], 4))
        assert printed == pytest.approx(row["J"], abs=3e-4), row["arm"]


def test_an_arm_whose_score_does_not_add_up_is_refused(assets):
    with pytest.raises(ValueError, match="does not add up"):
        assets.check_score({"arm": "x", "J": 0.5, "cost": 2.0, "violation": 0.05, "jain": 0.97})


def test_percentages_of_the_comparison_table_match_the_figure_sheet(assets):
    sheet = assets.sheet_percentages()
    checked = [r for r in assets.comparison_rows() if r["test"] in sheet]

    assert {"JN-C1", "JN-B1", "JN-B4", "AC-H3", "HO-B1", "HO-B4", "HO-C1"} <= {r["test"] for r in checked}
    for row in checked:
        assert row["percent"] == pytest.approx(sheet[row["test"]], abs=0.06), row["test"]


def test_points_won_and_lost_are_counted_from_the_runs(assets):
    rows = {r["test"]: r for r in assets.comparison_rows()}

    # joint and decoupled search tie wherever only the replica knob acts: 24 of 60 points, 12 of 24
    assert (rows["JN-C1"]["won"], rows["JN-C1"]["lost"]) == (26, 10)
    assert (rows["HO-C1"]["won"], rows["HO-C1"]["lost"]) == (2, 10)
    for row in rows.values():
        if row["label"] != "Decoupled search":
            assert row["won"] + row["lost"] == row["points"], row["test"]


def test_a_count_that_contradicts_its_record_is_refused(assets):
    with pytest.raises(ValueError, match="record says"):
        assets.check_won("JN-C1", won=30, points=60, printed="43%")


def test_the_text_splits_the_tie_with_capped_hpa_as_the_table_does(assets):
    arm = {r["arm"]: r for r in assets.arm_rows()}
    parts = assets.score_parts(arm["jcac_converged"], arm["hpa_fair_capped"])
    text = " ".join((HERE / "sec-results.tex").read_text(encoding="utf-8").split())

    assert [round(p, 3) for p in parts] == [-0.043, 0.030, 0.003]
    assert "lowers $J$ by 0.043" in text
    assert "takes back 0.030" in text and "another 0.003" in text


def test_tier_table_puts_the_measured_ladder_beside_the_assumed_one(assets):
    measured = assets.measured_tiers()

    assert [round(measured[t]["ratio"], 3) for t in ("small", "mid", "large")] == [1.0, 1.475, 1.518]
    assert [round(measured[t]["seconds"], 1) for t in ("small", "mid", "large")] == [2.1, 3.1, 3.2]


def test_campaign_totals_hold_and_every_protocol_came_before_its_runs(assets):
    rows = assets.campaign_rows()

    assert sum(r["runs"] for r in rows) == 33_612
    assert (sum(r["passed"] for r in rows), sum(r["tests"] for r in rows)) == (27, 69)
    # minutes from the protocol's commit to the first run, the shortest of the campaign's experiments
    assert {r["tag"]: round(r["lead"], 1) for r in rows} == {
        "FJ": 0.2, "RT": 83.1, "JN": 2.9, "AC": 20.7, "QL": 11.5, "HO": 2.8, "WD": 2.4,
        "RV": 0.2, "TA": 2.2, "CS": 0.1, "BM": 1.0, "LV": 1.0}


def test_level_rows_of_the_chain_are_shares_of_the_comparators_score(assets):
    rows = {r["test"]: r for r in assets.level_rows()}

    assert rows["LV-T1"]["pct"] == pytest.approx(-2.7, abs=0.05)
    assert rows["LV-T1"]["hi"] < 0 < rows["LV-B4"]["lo"]
    assert rows["LV-B1"]["lo"] < 0 < rows["LV-B1"]["hi"]


def test_committed_tables_are_what_the_generator_writes(assets):
    for name, tex in assets.tables().items():
        assert (HERE / "tables" / f"{name}.tex").read_text(encoding="utf-8") == tex, name


def test_abstract_is_within_the_journal_limit():
    tex = (HERE / "main.tex").read_text(encoding="utf-8")
    abstract = tex.split("\\begin{abstract}")[1].split("\\end{abstract}")[0]
    words = re.sub(r"\\[a-zA-Z]+", " ", abstract).split()

    assert len(words) <= ABSTRACT_LIMIT


def manuscript_files() -> list[Path]:
    """Every LaTeX file the manuscript is built from: its own sections and the tables they read."""
    own = sorted(HERE.glob("*.tex"))
    text = "".join(path.read_text(encoding="utf-8") for path in own)
    tables = sorted(set(re.findall(r"\\input\{(tables/\w+\.tex)\}", text)))
    return [*own, *(HERE / name for name in tables)]


def test_the_manuscript_is_not_a_copy_of_the_conference_paper():
    overlap = load("text_overlap", REPO / "scripts" / "text_overlap.py")
    conference = overlap.file_words(REPO / "research" / "paper-ieee" / "main.tex")

    sources = manuscript_files()

    assert HERE / "tables" / "tab_campaigns.tex" in sources
    assert overlap.union_share(conference, overlap.compare(conference, sources, workers=1)) < SHARED_LIMIT
