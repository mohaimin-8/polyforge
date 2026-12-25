"""Build the arXiv source archive of programme 2's paper (WP24).

    python research/paper-p2/make_arxiv.py            # refuses while a result is pending
    python research/paper-p2/make_arxiv.py --draft    # builds anyway, named ...-DRAFT.zip

Steps: rebuild the figures from their reports, compile the paper (latexmk), and
check that no \\pending{} marker is left in the sources (a preprint must not
go out with a result missing; --draft overrides, for review copies only).
The archive holds main.tex, the section files, macros.tex, the compiled
bibliography (main.bbl, so arXiv needs neither .bib file nor the thesis
path), the figures and a README; it is written to research/out/arxiv/
(git-ignored), named after the commit, and never overwrites one.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = REPO / "research" / "out" / "arxiv"
PENDING = re.compile(r"\\pending\{")
SECTIONS = ["macros.tex", "sec-intro.tex", "sec-setting.tex", "sec-index.tex", "sec-substrates.tex",
            "sec-results.tex", "sec-registered.tex", "sec-related.tex", "sec-threats.tex",
            "sec-artifacts.tex", "sec-conclusion.tex", "sec-proofs.tex"]
FIGURES = ["figures/dose_response.pdf", "figures/load_sweep.pdf", "figures/index_gain.pdf"]


def run(cmd: list[str], cwd: Path) -> None:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        tail = (proc.stdout + proc.stderr).strip().splitlines()[-15:]
        raise SystemExit(f"{' '.join(cmd)} failed (exit {proc.returncode}):\n" + "\n".join(tail))


def pending_markers() -> list[str]:
    """Every \\pending{} use in the paper's sources (macros.tex defines it, so it is skipped)."""
    found = []
    for name in ["main.tex"] + [s for s in SECTIONS if s != "macros.tex"]:
        for n, line in enumerate((HERE / name).read_text(encoding="utf-8").splitlines(), 1):
            if PENDING.search(line) and not line.lstrip().startswith("%"):
                found.append(f"{name}:{n}: {line.strip()[:100]}")
    return found


def commit() -> str:
    proc = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=REPO, capture_output=True, text=True)
    return proc.stdout.strip() or "nogit"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--draft", action="store_true", help="build even with pending results (review copy)")
    args = ap.parse_args(argv)
    left = pending_markers()
    if left and not args.draft:
        print(f"{len(left)} result(s) still pending; a preprint is built once they exist:", file=sys.stderr)
        for line in left:
            print("  " + line, file=sys.stderr)
        return 2
    run([sys.executable, str(HERE / "figures" / "make_figures.py")], REPO)
    run(["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", "main.tex"], HERE)
    OUT.mkdir(parents=True, exist_ok=True)
    zip_path = OUT / f"polyforge-p2-arxiv-{commit()}{'-DRAFT' if left else ''}.zip"
    if zip_path.exists():
        raise SystemExit(f"{zip_path} exists; a built archive is never replaced")
    readme = ("Source of the programme-2 paper. Compile with pdflatex (elsarticle class); the\n"
              "bibliography is precompiled in main.bbl.\n")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in ["main.tex", "main.bbl"] + SECTIONS + FIGURES:
            zf.write(HERE / name, name)
        zf.writestr("00README.txt", readme)
    print(f"{zip_path}: {len(SECTIONS) + len(FIGURES) + 3} files"
          + (f"; DRAFT, {len(left)} result(s) pending" if left else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
