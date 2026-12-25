"""Numbers the roadmap and the reproduction guides quote must still be true.

The records are gated byte-for-byte by scripts/reproduce.py. The roadmap is
prose that COPIES from them, and nothing checked the copy. Session 43 found
`0.3166` quoted in three places for a node share that RESULTS_MULTINODE.md
reports as `0.3165` -- a transcription slip in the document that drives
execution, invisible to every gate in the repo because no gate reads prose.

The direction of the check matters: if the roadmap quotes a figure, the record
must contain it. It does NOT require the roadmap to keep quoting anything, so
dropping a claim is free and changing a measured value is not.

The guides quote how much the reproduction scripts rebuild. On 2026-12-24
docs/REPRODUCE.md still said 73 records and 21 figures, when the gate had 92
and 23, so those totals are held to the scripts' own lists here.

The papers, the thesis and the guides also state how many protocols there are and
how many tests the ledger counts. On 2026-12-25 one thesis chapter still counted 65
protocols when there were 66, so those totals are held to the files here too.

A sentence can also be wrong without a wrong digit. The same audit found readings that the
records contradict, one of them with the wrong sign (self-calibration "earned" a d_z of
+0.46 on violation, which is a loss). RETIRED lists those readings for the texts that state
results.

Run: python -m pytest scripts/test_roadmap_claims.py -q
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
ROADMAP = REPO_ROOT / "docs" / "FINAL_ROADMAP.md"
ANALYSIS = REPO_ROOT / "research" / "analysis"
MIRRORED_PROTOCOLS = 48  # the first ones, frozen on the Open Science Framework

# (what it is, the exact string, the record that must contain it)
CLAIMS = [
    ("S3 eight-tenant floor", "0.126189", "RESULTS_SEPARATION_MT_V3.md"),
    ("M2 share of overshoot from the budget cap", "79.5", "RESULTS_WINDOW_CHARACTER.md"),
    ("W7 node share, worker 1", "0.3165", "RESULTS_MULTINODE.md"),
    ("W7 node share, busiest", "0.3815", "RESULTS_MULTINODE.md"),
    ("W7 node share, worker 3", "0.3019", "RESULTS_MULTINODE.md"),
    ("W7 placement hypothesis", "MN-H1", "RESULTS_MULTINODE.md"),
    ("attempt 10 request count", "25,806,353", "RESULTS_LIVE_SOAK_V8.md"),
    ("attempt 10 recovery hypothesis", "SK-H1", "RESULTS_LIVE_SOAK_V8.md"),
    ("L5 trace-driven hypotheses", "TL-H1", "RESULTS_TRACE_LIVE.md"),
    ("L5 delivery gate", "TL-H3", "RESULTS_TRACE_LIVE.md"),
    ("cost claim at budget parity", "BP-H1", "RESULTS_BUDGET_PARITY.md"),
    ("learned-controller comparison", "LR-H1", "RESULTS_LEARNED.md"),
    ("C1 oracle same-model precision", "0.4898", "RESULTS_CACHE_CEILING.md"),
]


@pytest.mark.parametrize("what,value,record", CLAIMS,
                         ids=[c[0].replace(" ", "_") for c in CLAIMS])
def test_a_quoted_number_matches_its_record(what, value, record):
    roadmap = ROADMAP.read_text(encoding="utf-8")
    if value not in roadmap:
        pytest.skip(f"the roadmap no longer quotes {value} for {what}")
    path = ANALYSIS / record
    assert path.exists(), f"{record} is missing; {what} has no source"
    assert value in path.read_text(encoding="utf-8"), (
        f"the roadmap quotes {value} for {what}, but {record} does not "
        f"contain it -- the prose and the measurement have diverged")


def test_the_claim_table_is_not_silently_empty():
    assert len(CLAIMS) >= 13, "claims were removed; this check would pass on nothing"


def _script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _quoted(guide: str, pattern: str) -> set[int]:
    """Every number the guide puts before the words in `pattern`, markup and line breaks ignored."""
    text = " ".join((REPO_ROOT / guide).read_text(encoding="utf-8").replace("*", "").split())
    return {int(n) for n in re.findall(rf"\b(\d+) {pattern}", text)}


@pytest.mark.parametrize("guide", ["docs/REPRODUCE.md", "docs/RELEASE_CHECKLIST.md", "README.md"])
def test_a_guide_quotes_the_gates_own_totals(guide):
    gate = _script("reproduce")
    rebuilt = len(gate.RECORDS) + len(gate.CAMPAIGN_RECORDS)
    figures = len(list((REPO_ROOT / "eval" / "results" / "figures").glob("fig*.pdf")))
    assert _quoted(guide, r"(?:gated )?records\b") == {rebuilt}, guide
    assert _quoted(guide, r"figures\b") == {figures}, guide


@pytest.mark.parametrize("guide", ["docs/REPRODUCE.md", "research/PROGRAMME2.md"])
def test_a_guide_quotes_programme_2s_number_of_steps(guide):
    assert _quoted(guide, r"steps\b") == {len(_script("reproduce_programme2").STEPS)}, guide


def test_the_reproduction_guide_names_every_record_the_gate_leaves_out():
    guide = (REPO_ROOT / "docs" / "REPRODUCE.md").read_text(encoding="utf-8")
    missing = [name for name in _script("reproduce").UNGATED if f"`{name}`" not in guide]
    assert not missing, missing


@pytest.mark.parametrize("text", [
    "README.md", "docs/DEFENSE_QA.md", "docs/RELATED_WORK.md", "research/paper-ieee/main.tex",
    "research/paper-jss/sec-method.tex", "thesis/report/chapters/07-discussion.tex", "thesis/slides/slides.tex"])
def test_a_text_counts_the_protocols_that_exist(text):
    protocols = len(list(ANALYSIS.glob("PREREG_*.md")))
    quoted = _quoted(text, r"protocols\b")
    assert protocols in quoted, text
    assert quoted <= {protocols, MIRRORED_PROTOCOLS}, text


def test_the_chapter_the_answers_and_the_checklist_count_the_later_protocols():
    protocols = len(list(ANALYSIS.glob("PREREG_*.md")))
    chapter = "thesis/report/chapters/05-methodology.tex"
    assert _quoted(chapter, r"\\evfile\{PREREG") == {protocols}
    assert _quoted(chapter, r"written later") == {protocols - MIRRORED_PROTOCOLS}
    assert _quoted("docs/DEFENSE_QA.md", r"later ones are in git only") == {protocols - MIRRORED_PROTOCOLS}
    assert _quoted("docs/RELEASE_CHECKLIST.md", r"pre-registrations\b") == {protocols}


@pytest.mark.parametrize("text,words", [
    ("thesis/report/chapters/07-discussion.tex", r"it can judge"),
    ("docs/DEMO.md", r"campaigns with run data"),
    ("docs/RELEASE_CHECKLIST.md", r"campaigns with run data")])
def test_a_text_counts_the_campaigns_the_timing_gate_judges(text, words):
    ledger = (REPO_ROOT / "docs" / "REGISTRATION_LEDGER.md").read_text(encoding="utf-8")
    [judged] = re.findall(r"judged \(run timestamps available\): (\d+)\.", ledger)
    assert _quoted(text, words) == {int(judged)}, text


def _ledger_total(row: str) -> int:
    ledger = (ANALYSIS / "HYPOTHESIS_LEDGER.md").read_text(encoding="utf-8")
    [total] = re.findall(rf"^\| {re.escape(row)}[^|]*\| (\d+) \|$", ledger, flags=re.MULTILINE)
    return int(total)


@pytest.mark.parametrize("text", [
    "README.md", "docs/DEFENSE_QA.md", "docs/DEMO.md", "research/paper-ieee/main.tex",
    "research/paper-jss/sec-method.tex", "thesis/report/chapters/05-methodology.tex",
    "thesis/report/chapters/appendix-traceability.tex"])
def test_a_text_quotes_the_ledgers_totals(text):
    content = (REPO_ROOT / text).read_text(encoding="utf-8")
    for row in ("scored tests with a p-value", "registered PASS among them", "PASS surviving programme-wide Holm"):
        assert re.search(rf"\b{_ledger_total(row)}\b", content), f"{text}: {row}"


#: Readings the records contradict (audit of 2026-12-25), as patterns over text with single spaces.
RETIRED = (
    r"earns? (its|their) (term|keep)",
    r"winner tracks",
    r"declines? to spend memory",
    r"worst choice on real",
    r"safe to ship on by default",
    r"demand-shaped",
    r"dominat\w+ (the frontier|padding)",
    r"dominant defen[cs]e",
    r"reproduces? the v1 ranking",
)
#: Texts that state results in the present tense. Ledgers may quote a retired reading beside its correction.
STATING_TEXTS = (
    *sorted(REPO_ROOT.glob("thesis/report/chapters/*.tex")),
    REPO_ROOT / "thesis/slides/slides.tex",
    *(path for paper in ("paper-ieee", "paper-jss", "paper-p2")
      for path in sorted((REPO_ROOT / "research" / paper).glob("*.tex"))),
    REPO_ROOT / "README.md",
    REPO_ROOT / "docs/RELATED_WORK.md",
    REPO_ROOT / "eval/results/figures/FIGURES.md",
)


@pytest.mark.parametrize("text", STATING_TEXTS, ids=lambda path: path.relative_to(REPO_ROOT).as_posix())
def test_a_text_does_not_state_a_retired_reading(text):
    flat = " ".join(text.read_text(encoding="utf-8").split())
    found = [match.group(0) for pattern in RETIRED for match in re.finditer(pattern, flat, re.IGNORECASE)]
    assert not found, f"{text.name} states a reading its record contradicts: {found}"
