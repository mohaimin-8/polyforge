"""Counting the cells' prompts: which prompt has which row, what is written, what is refused."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cell_schedules as cs  # noqa: E402
import prompt_tokens as pt  # noqa: E402


def write_cell(schedules: Path, inputs: Path, cell: int, prompts: dict[int, str], broken: bool = False) -> None:
    (schedules / f"cell{cell:02d}").mkdir(parents=True)
    requests = [{"seq": i, "t": float(i), "tenant": "t00", "prompt": p} for i, p in enumerate(prompts.values())]
    (schedules / f"cell{cell:02d}" / "schedule.json").write_text(json.dumps({"requests": requests}), encoding="utf-8")
    cs.write_table(inputs / f"cell{cell:02d}.csv.gz", [
        {"seq": i, "t": float(i), "tenant": "t00", "warmup": 0, "vector_row": row,
         "prompt_bytes": len(p.encode()) + int(broken)} for i, (row, p) in enumerate(prompts.items())])


def test_every_prompt_of_every_cell_is_counted_once_and_read_back(tmp_path, monkeypatch, capsys):
    a, b = (tmp_path / "s1", tmp_path / "i1"), (tmp_path / "s2", tmp_path / "i2")
    write_cell(*a, 0, {7: "one two", 9: "three"})
    write_cell(*a, 1, {7: "one two"})
    write_cell(*b, 0, {12: "\u09ac\u09be\u0982\u09b2\u09be four five"})
    asked = []
    monkeypatch.setattr(pt, "by_server", lambda text: asked.append(text) or 29 + len(text.split()))
    out = tmp_path / "tokens.csv.gz"
    assert pt.main(["--schedules", str(a[0]), str(b[0]), "--inputs", str(a[1]), str(b[1]), "--out", str(out)]) == 0
    assert pt.read(out) == {7: 31, 9: 30, 12: 32} and len(asked) == 3
    assert "3 prompts, 31.0 tokens" in capsys.readouterr().out
    first = out.read_bytes()
    pt.write(out, {12: 32, 9: 30, 7: 31})
    assert out.read_bytes() == first and b"four" not in first


def test_a_table_of_another_schedule_is_refused(tmp_path):
    write_cell(tmp_path / "s", tmp_path / "i", 3, {7: "one"}, broken=True)
    with pytest.raises(SystemExit, match="cell03"):
        pt.prompts_by_row(tmp_path / "s", tmp_path / "i")


def test_the_count_is_that_of_the_template_and_the_text_together(monkeypatch):
    seen = []

    def server(path, payload, server=pt.SERVER):
        seen.append((path, payload))
        return {"prompt": "<sys>Hello"} if path == "/apply-template" else {"tokens": [1, 2, 3]}
    monkeypatch.setattr(pt, "ask", server)
    assert pt.by_server("Hello") == 3
    assert seen[0][1] == {"messages": [{"role": "user", "content": "Hello"}]}
    assert seen[1][1] == {"content": "<sys>Hello", "add_special": True, "parse_special": True}


def test_the_known_cells_are_all_counted():
    tokens = pt.read(HERE / "prompt_tokens_known.csv.gz")
    for folder in ("inputs", "inputs_v2"):
        rows = {r["vector_row"] for path in (HERE / folder).glob("cell*.csv.gz") for r in cs.read_table(path)}
        assert rows and rows <= set(tokens)
    assert min(tokens.values()) >= 30
