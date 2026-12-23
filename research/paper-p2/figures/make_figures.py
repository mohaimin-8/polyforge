"""Figures of the programme-2 paper, generated from the committed reports.

Each figure reads the generated report it illustrates (not the raw runs), so
the figure and the report cannot disagree: the report is rebuilt from its
runs by scripts/reproduce_programme2.py, and this script only redraws it.

    python research/paper-p2/figures/make_figures.py

writes dose_response.pdf and index_gain.pdf next to this file.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DOSE = REPO / "research" / "theory" / "DOSE_RESPONSE_PILOT.md"
CELL = re.compile(r"([+-]?\d+\.\d+) \[([+-]?\d+\.\d+), ([+-]?\d+\.\d+)\]")
PAIR = re.compile(r"(\d+\.\d+) / (\d+\.\d+)")
# matplotlib stamps the build time into a PDF; without it the same report gives
# the same bytes, so a rebuilt figure shows as changed only when it changed.
NO_DATE = {"CreationDate": None}
# One colour per coupling level, the same in both figures (colour-blind safe).
COLOURS = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#D55E00"]


def table(text: str, heading: str) -> tuple[list[str], list[str], list[list[str]]]:
    """(column labels, row labels, cells) of the first markdown table after a heading."""
    lines = text.split(heading, 1)[1].splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith("|"))
    end = next((i for i in range(start, len(lines)) if not lines[i].startswith("|")), len(lines))
    rows = lines[start:end]
    head = [c.strip() for c in rows[0].strip("|").split("|")]
    body = [[c.strip() for c in r.strip("|").split("|")] for r in rows[2:]]
    return head[1:], [r[0] for r in body], [r[1:] for r in body]


def dose_tables() -> tuple[list[int], list[str], list[list[tuple[float, float, float]]], list[list[float]]]:
    text = DOSE.read_text(encoding="utf-8")
    widths, kappas, gain_cells = table(text, "## Gain by regime")
    _, kappas2, idx_cells = table(text, "## Mean index and mean one-step loss by regime")
    if kappas != kappas2:
        raise SystemExit("the two tables of DOSE_RESPONSE_PILOT.md list different kappas")
    gains = [[tuple(float(v) for v in CELL.fullmatch(c).groups()) for c in row] for row in gain_cells]
    index = [[float(PAIR.fullmatch(c).group(1)) for c in row] for row in idx_cells]
    return [int(w) for w in widths], kappas, gains, index


def dose_response(widths, kappas, gains) -> None:
    fig, ax = plt.subplots(figsize=(5.0, 3.3))
    for i, (kappa, row) in enumerate(zip(kappas, gains)):
        mean = [g[0] for g in row]
        err = [[g[0] - g[1] for g in row], [g[2] - g[0] for g in row]]
        ax.errorbar(widths, mean, yerr=err, marker="o", ms=3.5, lw=1.2, capsize=2,
                    color=COLOURS[i], label=f"$\\kappa$ = {kappa}")
    ax.axhline(0, color="0.5", lw=0.8)
    ax.set_xscale("log", base=2)
    ax.set_xticks(widths, [str(w) for w in widths])
    ax.set_xlabel("step width (replicas per interval)")
    ax.set_ylabel("gain of joint search (J)")
    ax.legend(fontsize=7, frameon=False, ncol=1)
    fig.tight_layout()
    fig.savefig(HERE / "dose_response.pdf", metadata=NO_DATE)
    plt.close(fig)


def index_gain(widths, kappas, gains, index) -> None:
    fig, ax = plt.subplots(figsize=(5.0, 3.3))
    for i, kappa in enumerate(kappas):
        ax.scatter(index[i], [g[0] for g in gains[i]], s=16, color=COLOURS[i], label=f"$\\kappa$ = {kappa}")
    ax.axhline(0, color="0.5", lw=0.8)
    ax.set_xscale("log")
    ax.set_xlabel("mean interaction index of the joint planner's decisions")
    ax.set_ylabel("gain of joint search (J)")
    ax.legend(fontsize=7, frameon=False)
    fig.tight_layout()
    fig.savefig(HERE / "index_gain.pdf", metadata=NO_DATE)
    plt.close(fig)


def main() -> int:
    widths, kappas, gains, index = dose_tables()
    dose_response(widths, kappas, gains)
    index_gain(widths, kappas, gains, index)
    print(f"wrote {HERE / 'dose_response.pdf'} and {HERE / 'index_gain.pdf'} from {DOSE.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
