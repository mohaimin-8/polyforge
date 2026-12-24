"""The overlap measure behind the similarity figures in research/paper-ieee/SUBMISSION.md."""

from __future__ import annotations

import shutil
from itertools import product
from pathlib import Path
from string import ascii_lowercase

import pytest

import text_overlap as T


def words(n: int) -> list[str]:
    """The first n of aa, ab, ac, ...: all different, letters only."""
    return ["".join(pair) for pair in product(ascii_lowercase, repeat=2)][:n]


def test_a_run_shorter_than_eight_words_is_not_shared():
    assert T.shared_positions(words(7) + ["x"], words(7) + ["y"]) == set()


def test_every_word_of_a_long_enough_run_counts_once():
    paper = ["one", "two", *words(10), "three"]

    assert T.shared_positions(paper, ["four", *words(10), "five"]) == set(range(2, 12))


def test_latex_markup_citations_and_comments_are_not_words():
    text = "We % a remark\nshow\\cite{k8shpa} that \\emph{joint} search~\\ref{sec:x} costs 33{,}612 runs, or 1.6\\%."

    assert T.words(T.detex(text)) == ["we", "show", "that", "joint", "search", "costs", "33,612", "runs", "or", "1.6"]


def test_words_broken_at_a_line_end_are_joined():
    assert T.words("receding-\nhorizon con-\ntrol") == ["recedinghorizon", "control"]


def test_a_hyphenated_word_reads_the_same_inside_a_line_and_across_two():
    assert T.words("receding-horizon control") == T.words("receding-\nhorizon control")


def test_references_are_left_out_of_a_pdf_text():
    body = "one two three\nREFERENCES\n[1] four five six\n"

    assert T.words(T.without_references(body)) == ["one", "two", "three"]


def page(lines: list[tuple[int, int, str]]) -> bytes:
    """A one-page PDF with each text at its position, written in the order given."""
    text = " ".join(f"1 0 0 1 {x} {y} Tm ({content}) Tj" for x, y, content in lines)
    stream = f"BT /F1 10 Tf {text} ET"
    objects = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
               "<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
               f"<</Length {len(stream)}>>stream\n{stream}\nendstream",
               "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj{body}endobj\n"
    table = "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    size = len(objects) + 1
    return (f"{out}xref\n0 {size}\n0000000000 65535 f \n{table}"
            f"trailer<</Size {size}/Root 1 0 R>>\nstartxref\n{len(out)}\n%%EOF\n").encode("ascii")


needs_pdftotext = pytest.mark.skipif(shutil.which("pdftotext") is None, reason="needs pdftotext (Poppler)")


@needs_pdftotext
def test_a_word_broken_at_a_line_end_of_a_pdf_is_joined(tmp_path: Path):
    paper = tmp_path / "paper.pdf"
    paper.write_bytes(page([(50, 700, "receding hori-"), (50, 688, "zon control")]))

    assert T.file_words(paper) == ["receding", "horizon", "control"]


@needs_pdftotext
def test_references_that_start_in_the_next_column_are_left_out_too(tmp_path: Path):
    paper = tmp_path / "paper.pdf"
    paper.write_bytes(page([(50, 700, "one two three"), (50, 100, "REFERENCES"), (330, 700, "[1] four five six")]))

    assert T.file_words(paper) == ["one", "two", "three"]


def test_report_lists_the_largest_source_first_and_counts_the_union(tmp_path: Path):
    paper = words(40)
    sources = {"small.md": " ".join(words(10)), "large.md": " ".join(words(20)), "none.md": "nothing here"}
    for name, text in sources.items():
        (tmp_path / name).write_text(text, encoding="utf-8")

    report = T.compare(paper, [tmp_path / n for n in sources], workers=1)

    assert [(Path(r.source).name, len(r.shared)) for r in report] == [("large.md", 20), ("small.md", 10)]
    assert T.union_share(paper, report) == 0.5


def test_a_missing_file_is_named_and_nothing_is_measured(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    paper = tmp_path / "paper.tex"
    paper.write_text("one two three", encoding="utf-8")

    with pytest.raises(SystemExit):
        T.main([str(paper), "--against", str(tmp_path / "gone.pdf")])

    assert "gone.pdf" in capsys.readouterr().err
