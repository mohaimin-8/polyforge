#!/usr/bin/env python3
"""How much of a paper's text also stands in the project's other public files.

    python scripts/text_overlap.py <paper.pdf or .tex>                  # against every tracked file
    python scripts/text_overlap.py <paper> --against <file> --list      # and show the shared passages

A conference checks a paper against what is already public, in total and per source. This measures
the same thing before the conference does. A word of the paper counts as shared with a source when it
lies in a run of at least eight words that the source holds in the same order. Numbers count as words,
so tables count too; the reference list does not. The figures in research/paper-ieee/SUBMISSION.md
come from here. PDF files are read with `pdftotext` (Poppler).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import NamedTuple

REPO = Path(__file__).resolve().parents[1]
RUN = 8                                 # words in a row that count as copied
MAX_BYTES = 6_000_000                   # larger files are data exports, not text
WORKERS = 4
SHOWN = 12
TEXT_SUFFIXES = frozenset({".md", ".tex", ".txt", ".html", ".cff", ".json", ".yml", ".yaml", ".py", ".go"})
LIGATURES = {"\ufb01": "fi", "\ufb02": "fl", "\u2019": "'", "\u2212": "-"}


class Shared(NamedTuple):
    """The positions of the paper's words that one source shares."""

    source: str
    shared: frozenset[int]


def words(text: str) -> list[str]:
    """Lower-case words and numbers. A hyphen joins its two parts, in a line or at its end."""
    for mark, plain in LIGATURES.items():
        text = text.replace(mark, plain)
    joined = re.sub(r"(\w)-\n?(?=\w)", r"\1", text)
    return re.findall(r"[a-z]+|\d+(?:[.,]\d+)*", joined.lower())


def detex(text: str) -> str:
    """The running text of a LaTeX file: no comments, citations, references or markup."""
    text = re.sub(r"(?<!\\)%.*", "", text)
    text = re.sub(r"~?\\(?:cite|ref|label|input|includegraphics|eqref)[a-z]*\*?(?:\[[^\]]*\])?\{[^}]*\}", " ", text)
    text = text.replace("{,}", ",").replace("\\,", " ").replace("\\%", "%")
    text = re.sub(r"\\[a-zA-Z]+\*?", " ", text)
    return re.sub(r"[{}$~^_\\]", " ", text)


def without_references(text: str) -> str:
    """A PDF's text up to its last reference heading."""
    headings = list(re.finditer(r"(?mi)^\s*references\s*$", text))
    return text[:headings[-1].start()] if headings else text


def pdf_text(path: Path) -> str:
    """The text in the order it was written (-raw). Reading order can print the reference entries at
    the top of a page's second column before their heading, and so into the paper's own text."""
    command = ["pdftotext", "-enc", "UTF-8", "-eol", "unix", "-raw", str(path), "-"]
    done = subprocess.run(command, capture_output=True, check=True)
    return done.stdout.decode("utf-8", errors="replace")


def file_words(path: Path) -> list[str]:
    """The words of one file, read the way its type needs."""
    if path.suffix == ".pdf":
        return words(without_references(pdf_text(path)))
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix == ".tex":
        return words(detex(text.split("\\begin{thebibliography}")[0]))
    return words(re.sub(r"[*`_|<>]", " ", text))


def runs(tokens: Sequence[str]) -> set[tuple[str, ...]]:
    return {tuple(tokens[i:i + RUN]) for i in range(len(tokens) - RUN + 1)}


def shared_positions(paper: Sequence[str], source: Sequence[str]) -> set[int]:
    """Positions of the paper's words that lie in a run the source also has."""
    known = runs(source)
    starts = (i for i in range(len(paper) - RUN + 1) if tuple(paper[i:i + RUN]) in known)
    return {position for i in starts for position in range(i, i + RUN)}


def _one(job: tuple[tuple[str, ...], str]) -> Shared:
    paper, source = job
    return Shared(source, frozenset(shared_positions(paper, file_words(Path(source)))))


def compare(paper: Sequence[str], sources: Iterable[Path], workers: int = WORKERS) -> list[Shared]:
    """Every source that shares something with the paper, the largest share first."""
    jobs = [(tuple(paper), str(source)) for source in sources]
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            found = list(pool.map(_one, jobs, chunksize=8))
    else:
        found = [_one(job) for job in jobs]
    return sorted((f for f in found if f.shared), key=lambda f: (-len(f.shared), f.source))


def union_share(paper: Sequence[str], found: Iterable[Shared]) -> float:
    together = frozenset().union(*(f.shared for f in found))
    return len(together) / len(paper)


def tracked_files(skip: Path) -> list[Path]:
    """Tracked text and PDF files, without the folder the paper itself lives in."""
    listed = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z"], capture_output=True, check=True)
    paths = (REPO / name for name in listed.stdout.decode("utf-8").split("\0") if name)
    return [p for p in paths if p.is_file() and p.suffix in TEXT_SUFFIXES | {".pdf"}
            and p.stat().st_size <= MAX_BYTES and skip not in p.parents]


def passages(paper: Sequence[str], shared: Iterable[int]) -> list[str]:
    """The shared words as passages, in the paper's order."""
    out: list[list[int]] = []
    for position in sorted(shared):
        if out and position == out[-1][-1] + 1:
            out[-1].append(position)
        else:
            out.append([position])
    return [f"[{len(run)}] " + " ".join(paper[i] for i in run) for run in out]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paper", type=Path)
    parser.add_argument("--against", type=Path, nargs="+", help="these files instead of every tracked file")
    parser.add_argument("--own", type=Path, default=REPO / "research" / "paper-ieee",
                        help="the paper's own folder, left out of the comparison")
    parser.add_argument("--list", action="store_true", help="print the shared passages of the largest source")
    args = parser.parse_args(argv)
    missing = [str(p) for p in (args.paper, *(args.against or ())) if not p.is_file()]
    if missing:
        parser.error("no such file: " + ", ".join(missing))

    paper = file_words(args.paper)
    found = compare(paper, args.against or tracked_files(args.own.resolve()))
    print(f"{args.paper.name}: {len(paper)} words without references; shared = in a run of {RUN} or more")
    for item in found[:SHOWN]:
        source = Path(item.source).resolve()
        shown = source.relative_to(REPO) if REPO in source.parents else source
        print(f"  {len(item.shared) / len(paper):6.1%}  {len(item.shared):5d} words  {shown.as_posix()}")
    print(f"  {union_share(paper, found):6.1%}  all {len(found)} sources together")
    if args.list and found:
        print("\n".join(passages(paper, found[0].shared)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
