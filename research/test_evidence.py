"""EVIDENCE.md names every registered claim of programme 2, with the verdict and the numbers of its score file."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import evidence  # noqa: E402

PAGE = evidence.PAGE.read_text(encoding="utf-8")


def test_the_page_is_what_the_records_give():
    assert PAGE == evidence.page()


def test_tables_are_read_with_their_headings(tmp_path):
    file = tmp_path / "x.md"
    text = "text\n\n| a | b |\n|---|---:|\n| **H1** | 2 |\n| H2 | 3 |\n\n| c |\n|---|\n| 4 |\n"
    file.write_text(text, encoding="utf-8")
    assert evidence.tables(file) == [[{"a": "H1", "b": "2"}, {"a": "H2", "b": "3"}], [{"c": "4"}]]


@pytest.mark.parametrize("test", evidence.TESTS, ids=lambda t: t.name)
def test_no_registered_claim_is_left_out(test):
    """The claims are counted in the raw text of the score file, not through the page's own reader."""
    raw = (evidence.ROOT / test.score).read_text(encoding="utf-8")
    scored = re.findall(rf"^\| \**({test.prefix}[0-9a-j]+)\**[ |].*$", raw, re.M)
    section = PAGE.split(f"## {test.name}:")[1].split("\n## ")[0]
    listed = re.findall(rf"^\| ({test.prefix}[0-9a-j]+) \|.*\| (yes|\*\*no\*\*) \|$", section, re.M)
    assert [c for c, _ in listed] == sorted(set(scored)) and len(listed) == test.claims


def test_the_failed_claims_are_the_records_failed_claims():
    failed = {c.name for t in evidence.TESTS if not t.again for c in evidence.claims(t) if not c.supported}
    assert failed == {"H4", "H11d"}
    assert {c.name for t in evidence.TESTS if t.again for c in evidence.claims(t) if not c.supported} == {"H10c"}
    assert "**38 registered claims, 36 supported.** Not supported: H4 and H11d." in PAGE


def test_every_link_leads_to_a_file():
    links = re.findall(r"\]\(([^)#]+)\)", PAGE)
    assert len(links) > 20
    assert [x for x in links if not (evidence.PAGE.parent / x).exists()] == []


def test_every_number_of_the_closing_list_stands_in_a_file_that_its_line_names():
    section = PAGE.split("## What these records do not show")[1]
    lines = [x for x in section.split("\n- ")[1:]]
    assert len(lines) >= 6
    for line in lines:
        named = re.findall(r"\]\(([^)#]+)\)", line)
        text = "".join((evidence.PAGE.parent / n).read_text(encoding="utf-8") for n in named).replace("−", "-")
        words = re.sub(r"\]\([^)]+\)", "", line).replace("−", "-")
        for number in re.findall(r"(?<![\w.])[+-]?\d+\.\d+%?", words):
            assert number in text or number.lstrip("+-") in text, (number, line[:80])
