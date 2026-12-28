"""The rehearsal of the GPU test, and the two choices of its protocol that rest on it (programme 2, WP19 step 2).

On 28 December 2026 one whole session (gpu_session.py) ran on two rented T4 cards, with ten cells of a made-up draw:
loads of 0.60 to 1.30, on time within 10 s. Its records are rehearsal/session0/, its design is rehearsal/ran.json.

  score     its cells by the test's own scorer (gpu_score.py);
  target    how long a request may take in the test: by WP11's rule, LONE_TIMES the mean time that one took alone at
            the mid tier;
  loads     MADE cells as gpu_cells.py makes them, with loads over a wider range, predicted by every form with the
            rehearsal's law: how their attainment lies for each range of loads that the test could draw from;
  power     how often each form would meet both targets in a test of 20 cells from each range, if the primary form were
            right but for the cards' latencies, and these lay as far off as in the rehearsal: every cell gets one of the
            ten ratios of measured to predicted mean latency, all of a test turned the same way, as the rehearsal
            cannot say in which direction the next machine will be off.

    python rehearsal_report.py --out rehearsal/REHEARSAL.md
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Mapping, NamedTuple, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "validation"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import batch_sim as bs  # noqa: E402
import cell_schedules as cs  # noqa: E402
import gpu_cells  # noqa: E402
import gpu_fit  # noqa: E402
import gpu_load  # noqa: E402
import gpu_predict  # noqa: E402
import gpu_score  # noqa: E402
import score  # noqa: E402
import score_queue  # noqa: E402

PLACE = HERE / "rehearsal"
LONE_TIMES = 3
MADE, SEED = 360, 20261228
WIDE = (0.2, 1.3)
RANGES = ((0.60, 1.30), (0.50, 1.10), (0.40, 1.10), (0.40, 1.00), (0.30, 0.90))
CHOSEN = (0.50, 1.10)
FACTORS = np.exp(np.linspace(-0.4, 0.4, 81))      # by which a cell's latencies may lie off
TESTS = 2000


class Made(NamedTuple):
    load: float
    attained: tuple[float, ...]                    # by the primary form, its latencies multiplied by each of FACTORS
    others: Mapping[str, float]                    # by each of the other forms


def folders(tier: str) -> tuple[Path, dict, dict]:
    own = PLACE / "session0" / tier
    return own, gpu_score.read_json(own / "parameters.json"), gpu_score.read_json(own / "predictions.json")


def target_s() -> float:
    return LONE_TIMES * folders("mid")[1]["pools"]["1"]["l0_s"]


def made_cell(n: int, days: Mapping, windows: Mapping, lengths: gpu_fit.Lengths, slo_s: float) -> Made:
    """One cell at a random load, with every pool and stream equally often, and its attainments."""
    rng = np.random.default_rng([SEED, n])
    (tier, replicas), stream = (levels[i % len(levels)] for levels, i in (
        (gpu_cells.POOLS, n), (gpu_cells.STREAMS, n // len(gpu_cells.POOLS))))
    load = float(rng.uniform(*WIDE))
    window, day, start = cs.choose_anchor(windows[stream], *days[stream].shape, rng)
    cell = {"cell": n, "load": load, "tier": tier, "replicas": replicas, "window": window, "day": day,
            "start_bin": start}
    law = folders(tier)[1]
    pool = law["pools"][str(replicas)]
    rows, _ = gpu_cells.schedule(cell, pool["capacity_rps"], days[stream],
                                 range(gpu_load.CALIBRATION_PROMPTS, len(lengths)), SEED)
    asks = [bs.Ask(t, tier, *lengths[i]) for t, i in rows]
    latency, _ = bs.simulate(asks, {tier: replicas}, gpu_fit.host(pool, tier, law["slots"]), rng)
    scored = np.array([x for a, x in zip(asks, latency) if a.t >= cs.WARMUP_S])
    others = {"steps": gpu_predict.by_steps(cell, asks, pool, law["slots"], slo_s),
              "forgets": gpu_predict.by_fresh_steps(cell, asks, pool, law["slots"], slo_s),
              "static": gpu_predict.static(cell, [a.t for a in asks], pool, gpu_predict.registered_law(), slo_s)}
    return Made(load, tuple(float(np.mean(scored * f <= slo_s)) for f in FACTORS),
                {name: float(x["attainment"]) for name, x in others.items()})


def _made(job: tuple) -> Made:
    return made_cell(*job)


def made_cells(slo_s: float, n: int = MADE) -> list[Made]:
    days, windows = gpu_cells.streams()
    lengths = gpu_fit.read_lengths(PLACE / "session0" / "lengths.csv.gz")
    with ProcessPoolExecutor() as pool:
        return list(pool.map(_made, ((i, days, windows, lengths, slo_s) for i in range(n)), chunksize=8))


def latency_ratios(cells: Mapping[int, Mapping]) -> np.ndarray:
    """Every cell's measured mean latency over the predicted one, as a logarithm."""
    return np.log([x["measured"]["mean_latency_s"] / x["batches"]["mean_latency_s"] for x in cells.values()])


def predicted(m: Made, form: str) -> float:
    return float(np.interp(1.0, FACTORS, m.attained)) if form == "batches" else m.others[form]


def spread(made: Sequence[Made], loads: tuple[float, float]) -> dict:
    """How the predicted attainments lie for cells whose loads come from the range."""
    at = np.array([predicted(m, "batches") for m in made if loads[0] <= m.load < loads[1]])
    return {"cells": len(at), "below": float(np.mean(at < 0.1)),
            "quartiles": [float(q) for q in np.quantile(at, (0.25, 0.5, 0.75))]}


def passes(made: Sequence[Made], loads: tuple[float, float], ratios: np.ndarray, targets: Mapping,
           tests: int = TESTS) -> dict[str, float]:
    """Per form, the share of made-up tests that meet both targets: one cell from each of N strata of the range."""
    rng, edges = np.random.default_rng(SEED), np.linspace(*loads, gpu_cells.N + 1)
    met = dict.fromkeys(gpu_score.FORMS, 0)
    strata = [[m for m in made if low <= m.load < high] for low, high in zip(edges, edges[1:])]
    for _ in range(tests):
        off = rng.choice((-1.0, 1.0)) * rng.choice(ratios, size=len(strata))
        chosen = [cells[int(rng.integers(len(cells)))] for cells in strata]
        seen = [float(np.interp(np.exp(x), FACTORS, m.attained)) for m, x in zip(chosen, off)]
        for form in met:
            said = score.agreement([(predicted(m, form), x) for m, x in zip(chosen, seen)])
            met[form] += score_queue.verdict(said, targets)["both"]
    return {form: n / tests for form, n in met.items()}


def range_rows(made: Sequence[Made], ratios: np.ndarray, targets: Mapping) -> list[str]:
    out = ["| loads | cells | attainment below 0.1 | quartiles | `batches` meets both targets | `steps` | `forgets` | "
           "`static` |", "|---|---:|---:|---|---:|---:|---:|---:|"]
    for loads in RANGES:
        s = spread(made, loads)
        name = f"{loads[0]:.2f} to {loads[1]:.2f}"
        shares = " | ".join(f"{x:.0%}" for x in passes(made, loads, ratios, targets).values())
        out.append(f"| {f'**{name}**' if loads == CHOSEN else name} | {s['cells']} | {s['below']:.0%} | "
                   f"{', '.join(f'{q:.2f}' for q in s['quartiles'])} | {shares} |")
    return out


def choices(made: Sequence[Made], cells: Mapping[int, Mapping], targets: Mapping, slo_s: float) -> str:
    ratios = latency_ratios(cells)
    lone = {t: folders(t)[1]["pools"]["1"]["l0_s"] for t in ("mid", "large")}
    return "\n".join([
        "## What the test takes from it", "",
        f"**The latency target: {slo_s:.2f} s**, by WP11's rule {LONE_TIMES} times the mean time that a request took "
        f"alone at the smaller model, here {lone['mid']:.3f} s ({lone['large']:.3f} s at the larger one).", "",
        f"**The loads.** {len(made)} made-up cells at that target, predicted by every form with the rehearsal's law. A "
        "test needs cells over a wide range of attainment, not too many near zero, where a percentage error means "
        "nothing, and it must be one that a wrong form fails.", "", *range_rows(made, ratios, targets), "",
        f"The last four columns: the share of {TESTS} made-up tests of {gpu_cells.N} cells in which the form meets "
        "both targets, if the primary form is right but for latencies as far off as the rehearsal's (measured over "
        f"predicted mean latency: {', '.join(f'{x:.2f}' for x in np.exp(ratios))}).", ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    design = gpu_score.read_json(PLACE / "ran.json")
    gpu_score.check_session(design, PLACE / "session0", 0, gpu_cells.streams()[0])
    cells, left_out = gpu_score.by_cell(design, PLACE)
    text = gpu_score.report(design, cells, left_out, gpu_score.score_all(cells, design["targets"]), PLACE)
    head = ("# The rehearsal of the GPU test\n\nGenerated by `testbed/gpu/rehearsal_report.py`. One session on two T4 "
            "cards, 28 December 2026, before the protocol was fixed. It takes no part in the test.\n\n")
    slo_s = target_s()
    text = head + choices(made_cells(slo_s), cells, design["targets"], slo_s) + "\n" + text.split("\n", 2)[2]
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(text[:4000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
