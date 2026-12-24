"""eval/README.md is the schema guide the Zenodo deposit ships with the run databases.

Until 2026-12-24 it named three tables and seven of the metrics; the harness
writes four tables and 23 columns of metrics. A reader who has only the deposit
has no other description of them, so the guide must name each one.

Run: python -m pytest eval/tests/test_schema_guide.py -q
"""

from __future__ import annotations

from pathlib import Path

from harness import results

GUIDE = Path(__file__).resolve().parents[1] / "README.md"


def _schema_section() -> str:
    text = GUIDE.read_text(encoding="utf-8")
    return text.split("## Result schema", 1)[1].split("\n## ", 1)[0]


def test_the_guide_names_every_table_and_column(tmp_path):
    con = results.connect(tmp_path / "empty.duckdb")
    columns = con.execute("SELECT table_name, column_name FROM information_schema.columns "
                          "WHERE table_schema = 'main'").fetchall()
    con.close()
    assert {table for table, _ in columns} == {"runs", "run_attempts", "metrics", "timeseries"}
    section = _schema_section()
    missing = sorted({name for pair in columns for name in pair if f"`{name}`" not in section})
    assert not missing, missing
