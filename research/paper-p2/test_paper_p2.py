"""The programme-2 paper: its pending guard, its figures' source, its abstract's length."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ABSTRACT_LIMIT = 250        # Journal of Systems and Software (research/paper-jss/README.md)


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def arxiv():
    return load("make_arxiv", HERE / "make_arxiv.py")


def test_every_section_the_paper_inputs_is_packed(arxiv):
    inputs = re.findall(r"^\\input\{([\w-]+)\}", (HERE / "main.tex").read_text(encoding="utf-8"), re.M)

    assert {f"{name}.tex" for name in inputs} == set(arxiv.SECTIONS)


def test_every_figure_the_paper_includes_is_packed(arxiv):
    text = "".join((HERE / s).read_text(encoding="utf-8") for s in arxiv.SECTIONS)

    assert {f"figures/{f}" for f in re.findall(r"\\ptwofigdir ([\w.]+)\}", text)} == set(arxiv.FIGURES)


def test_a_pending_result_blocks_the_final_archive(arxiv, monkeypatch, capsys):
    monkeypatch.setattr(arxiv, "pending_markers", lambda: ["sec-registered.tex:80: H1"])
    monkeypatch.setattr(arxiv, "run", lambda *a: pytest.fail("built although a result is pending"))

    assert arxiv.main([]) == 2
    assert "still pending" in capsys.readouterr().err


def test_figures_refuse_a_report_whose_tables_disagree(tmp_path, monkeypatch):
    figures = load("make_figures", HERE / "figures" / "make_figures.py")
    report = tmp_path / "DOSE.md"
    report.write_text("## Gain by regime\n\n| k | 1 |\n|---|---|\n| 0 | +0.1 [+0.0, +0.2] |\n\n"
                      "## Mean index and mean one-step loss by regime\n\n| k | 1 |\n|---|---|\n| 1 | 0.1 / 0.2 |\n",
                      encoding="utf-8")
    monkeypatch.setattr(figures, "DOSE", report)

    with pytest.raises(SystemExit, match="different kappas"):
        figures.dose_tables()


def test_abstract_is_within_the_journal_limit():
    tex = (HERE / "main.tex").read_text(encoding="utf-8")
    body = tex.split(r"\begin{abstract}")[1].split(r"\end{abstract}")[0]
    body = re.sub(r"\\pending\{([^}]*)\}", r"\1", body)
    words = [w for w in re.split(r"[\s~]+", re.sub(r"\\[a-zA-Z]+|[{}$]", " ", body)) if re.search(r"\w", w)]

    assert len(words) <= ABSTRACT_LIMIT, len(words)
