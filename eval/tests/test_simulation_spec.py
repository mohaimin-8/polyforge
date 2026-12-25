"""docs/SIMULATION_SPEC.md must match the code that runs the campaigns.

The generator quotes live constants, arm definitions and tuned parameters.
Nothing forced a regeneration, so the document went stale once (2026-11-10:
the four GPU-ladder arms tuned for LEVEL2 were missing). This test fails
whenever the code changes and the document does not.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def generator():
    spec = importlib.util.spec_from_file_location("simulation_spec", REPO / "scripts" / "simulation_spec.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_committed_spec_matches_the_code(generator):
    generator.model.set_model_form()  # published plant, whatever an earlier test left behind
    committed = generator.OUT.read_text(encoding="utf-8")
    assert generator.render() == committed, "stale: run python scripts/simulation_spec.py"


def test_the_spec_shows_what_the_audit_of_december_found_nowhere_in_words(generator):
    """How each search decides, when it stays put, and what a refused request costs the replicas."""
    generator.model.set_model_form()
    spec = generator.render()
    for search in ("_best_for_tenant", "_best_for_tenant_decoupled", "_best_for_tenant_knobwise"):
        assert f"def {search}(" in spec, search
    assert "only where the move scores strictly better than staying" in spec
    assert "| share of an AI request's work units by tier (`none`: refused) | {'none': 1.0," in spec


def test_the_plant_keeps_no_backlog_and_the_spec_says_so(generator):
    """An overloaded interval leaves nothing behind: the next one scores as if it had been quiet."""
    model, simulate = generator.model, importlib.import_module("simulate")
    model.set_model_form()
    quiet, flood = ({"t": model.Demand(rps={"crud_read": 20.0, "chat": chats})} for chats in (1.0, 500.0))
    scored = {name: simulate.run("static", ["t"], [quiet, first, quiet]).rows
              for name, first in (("quiet", quiet), ("flood", flood))}
    during, after = ({name: rows[i] for name, rows in scored.items()} for i in (0, 1))
    assert during["flood"]["violation"] > during["quiet"]["violation"]
    assert after["flood"] == after["quiet"]
    spec = generator.render()
    assert "| a plan is made from | the demand of the interval that has just ended |" in spec
    assert "| ... and scored on | the interval that follows, whose demand it did not see |" in spec
    assert "| carried from one interval to the next | the configuration only: no backlog of unserved requests |" in spec


def test_check_mode_writes_nothing_and_reports_staleness(generator, tmp_path, monkeypatch):
    generator.model.set_model_form()
    stale = tmp_path / "SIMULATION_SPEC.md"
    stale.write_text("old\n", encoding="utf-8")
    monkeypatch.setattr(generator, "OUT", stale)
    assert generator.main(["--check"]) == 1
    assert stale.read_text(encoding="utf-8") == "old\n"
    assert generator.main([]) == 0
    assert generator.main(["--check"]) == 0
