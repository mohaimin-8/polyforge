"""The programme-wide hypothesis ledger is parsed from the records, not typed.

Audit 2026-09-26: Holm is applied only within each record, across ~48
pre-registrations; nothing said which registered PASS verdicts survive a
programme-wide correction.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent

TABLE = """# R
## HT2 (confirmatory)
| baseline | n | J diff | p | d_z | verdict |
|---|---:|---:|---:|---:|---|
| **HPA** | 96 | -0.2 | 3.1e-05 | -0.4 | PASS |
| FIRM | 96 | -0.2 | 0.0133 | -0.4 | FAIL |
| note | 96 | — | — | — | descriptive |

| id | test | n | effect | d_z | Wilcoxon p | Holm alpha | paired-t p | verdict |
|---|---|---:|---|---:|---:|---:|---:|---|
| **TP-H1a** | cost | 96 | -52% | -0.39 | 0.0133 | 0.0125 | 0.000205 | FAIL |
"""


def _mod(monkeypatch, tmp_path):
    monkeypatch.setenv("POLYFORGE_ANALYSIS_OUT", str(tmp_path))
    spec = importlib.util.spec_from_file_location("hl", HERE / "hypothesis_ledger.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_rows_are_parsed_with_their_heading_and_registered_p(monkeypatch, tmp_path):
    mod = _mod(monkeypatch, tmp_path)
    rows = mod.parse("R.md", TABLE)
    assert [(r["label"], r["verdict"], r["p"]) for r in rows] == [
        ("HPA", "PASS", 3.1e-05), ("FIRM", "FAIL", 0.0133), ("TP-H1a", "FAIL", 0.0133)]
    assert rows[0]["heading"] == "HT2 (confirmatory)"
    # The Wilcoxon column is the registered test, not the paired-t beside it.
    assert rows[2]["p"] == 0.0133


def test_benjamini_yekutieli_is_stricter_than_bh():
    spec = importlib.util.spec_from_file_location("hl2", HERE / "hypothesis_ledger.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    p = {"a": 0.001, "b": 0.01, "c": 0.02, "d": 0.03}
    # BH at q=0.05 rejects all four (0.03 <= 4/4*0.05); BY divides by c(4)=2.083.
    assert mod.benjamini_yekutieli(p, 0.05) == {"a": True, "b": True, "c": False, "d": False}


def test_record_builds_and_names_the_marginal_passes(monkeypatch, tmp_path):
    mod = _mod(monkeypatch, tmp_path)
    assert mod.main() == 0
    text = (tmp_path / mod.RECORD).read_text(encoding="utf-8")
    assert "programme-wide" in text.lower()
    assert "TP-H1a" in text                    # the ledger carries the registered tests


def test_a_table_with_verdicts_but_no_verdict_column_is_reported_not_dropped(monkeypatch, tmp_path):
    # Review of e2da26b: RESULTS_LIVE_SOAK_V8's per-injection table carries
    # PASS/FAIL in a blank-headed column and was silently skipped.
    mod = _mod(monkeypatch, tmp_path)
    text = "## SK\n| fault | deviation | |\n|---|---:|---|\n| cpu #1 | +66% | **FAIL** |\n"
    assert mod.parse("R.md", text) == []
    skipped = mod.uncounted("R.md", text)
    assert skipped == [{"record": "R.md", "section": "SK", "rows": 1}]


def test_rows_keep_their_section_and_subheading(monkeypatch, tmp_path):
    mod = _mod(monkeypatch, tmp_path)
    text = ("## BurstGPT\n### Hypotheses\n| id | p | verdict |\n|---|---:|---|\n"
            "| **TP-H1a** | 0.0133 | FAIL |\n")
    (row,) = mod.parse("R.md", text)
    assert row["section"] == "BurstGPT" and row["heading"] == "Hypotheses"


def test_wins_and_verdicts_in_a_sentence_are_reported_not_dropped(monkeypatch, tmp_path):
    # 2026-12-24: seven campaigns score each comparison WIN, and V3's H2' and
    # VTC's HV1 state their verdict in a sentence; none was counted or named.
    mod = _mod(monkeypatch, tmp_path)
    text = ("## HK-H1 composite-J win vs every baseline\n| baseline | p | verdict |\n|---|---:|---|\n"
            "| hpa | 4.7e-27 | WIN |\n| keda | 1.6e-78 | WIN |\n\n"
            "## H2′ (confirmatory) - mechanism\n| metric | p |\n|---|---:|\n| cost | 0.01183 |\n\n"
            "- violation below trend at p<0.01: **yes** (p=0.000581, d_z=-0.225)\n\n**H2′: PASS** - as measured.\n\n"
            "## OP-H2\n**OP-H2 FAIL** - spread 0.0055 (threshold 0.01).\n")
    assert mod.parse("R.md", text) == []
    assert [(r["label"], r["scored"], r["verdict"], r["ps"]) for r in mod.outside("R.md", text)] == [
        ("HK-H1", "WIN", "PASS", [4.7e-27, 1.6e-78]), ("H2′", "sentence", "PASS", [0.000581]),
        ("OP-H2", "sentence", "FAIL", [])]


def test_a_test_scored_in_a_table_is_not_listed_again_from_its_sentence(monkeypatch, tmp_path):
    mod = _mod(monkeypatch, tmp_path)
    text = ("## EP-H1\n| id | p | verdict |\n|---|---:|---|\n| **EP-H1a** | 0.2 | FAIL |\n\n"
            "**EP-H1a: FAIL** - as measured.\n\n## What this means\n**EP-H1a FAILS, and that is the finding.**\n")
    assert mod.outside("R.md", text) == []


def test_the_left_out_tests_enter_a_second_correction(monkeypatch, tmp_path):
    mod = _mod(monkeypatch, tmp_path)
    assert mod.main() == 0
    text = (tmp_path / mod.RECORD).read_text(encoding="utf-8")
    body = text.split("## Registered tests outside the counts", 1)[1].split("\n## ", 1)[0]
    (v3,) = [line for line in body.splitlines() if line.startswith("| `RESULTS_V3.md` | H2′ |")]
    # p = 0.00058 misses the strict threshold and clears the milder one.
    assert v3.split("|")[-3].strip() == "—" and v3.split("|")[-2].strip() == "reject"
    # Readers of the full ledger key on a PASS/FAIL cell in column four.
    assert all(line.split("|")[4].strip() not in ("PASS", "FAIL")
               for line in body.splitlines() if line.startswith("| `"))
