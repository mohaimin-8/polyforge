"""Two tests of the queue model counted a second time, from their raw requests and by their protocols' text
(programme 2).

  wp11c   `testbed/validation/PROTOCOL_V3.md`, 20 cells on the laptop's testbed. Written after its score.
  gpu     `testbed/gpu/PROTOCOL_GPU.md`, 20 cells on rented graphics cards. Written before any of them ran, and tried
          on the rehearsal's record.

It decides nothing: the verdicts are the scorers' (`score_queue.py`, `gpu_score.py`), and a difference is a defect to
be named in that test's log of deviations. It shares no code with them and uses the standard library alone, but for
one number: what the form that forgets says about the cards is not in the sessions' records, so the GPU test's own
program has to work it out.

    python cells_recount.py wp11c --runs ../validation/runs_v3 --cells ../validation/cells_v3.json \
        --predictions ../validation/predictions_v3.json --old ../validation/predictions_v3_wp11b.json \
        --report ../validation/VALIDATION_V3.md --out WP11C.md
    python cells_recount.py gpu --runs ../gpu/rehearsal --cells ../gpu/rehearsal/ran.json \
        --report ../gpu/rehearsal/REHEARSAL.md --out GPU_REHEARSAL.md
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import random
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Collection, Iterable, Mapping, Sequence
from urllib.parse import parse_qsl

HERE = Path(__file__).resolve().parent
ERROR_MAX, RANK_MIN = 0.25, 0.8                              # WP11's targets, the same in both protocols
SENT_WITHIN_S, SENT_SHARE = 0.1, 0.99                        # PROTOCOL_GPU.md, section 5
DRAWS, SEED = 5000, 20261228
WP11C_FORMS = ("batches", "steps", "apart", "requests_drawn", "wp11b")
GPU_FORMS = ("batches", "steps", "forgets", "static")
SAME = ("Every median error, rank correlation and verdict on attainment is the same as in the scorer's report, to the "
        "digits shown there. The intervals come from other random draws.")

Rows = list[dict[str, str]]
Forgetting = Callable[[Mapping, Path], float]


@dataclass(frozen=True)
class Cell:
    measured: tuple[float, ...]                              # the attainment of every run that counts
    predicted: Mapping[str, float]                           # and what each form said


@dataclass(frozen=True)
class Test:
    title: str
    forms: tuple[str, ...]
    targets: tuple[str, ...]                                 # the forms that have a verdict of their own
    cells: Mapping[int, Cell]
    left_out: list[str]
    objections: list[str]

    @property
    def memory_matters(self) -> bool:
        return meets(self, "steps") and not meets(self, "forgets")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def read_rows(path: Path) -> Rows:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


# --- WP11c -----------------------------------------------------------------------------------------------------------

def laptop_requests(rows: Rows) -> Rows:
    """The run's requests, one row each, with the tags that the load generator gave them."""
    return [{**r, **dict(parse_qsl(r["extra_tags"]))} for r in rows if r["metric_name"] == "wp10_latency_from_due"]


def laptop_attainment(requests: Rows, limit_ms: float) -> float:
    """Answered with 200 within the limit, over all requests after the warm-up."""
    scored = [r for r in requests if r["warmup"] == "false"]
    return sum(r["status"] == "200" and float(r["metric_value"]) <= limit_ms for r in scored) / len(scored)


def laptop_objections(rows: Rows, run: Mapping, check: Mapping) -> list[str]:
    """Section 5's reasons against a run, looked for again in its samples and its record."""
    lags, clock = [float(r["metric_value"]) for r in rows if r["metric_name"] == "wp10_schedule_lag"], run["clock"]
    late = statistics.quantiles(lags, n=100, method="inclusive")[98]
    shares, asked = check["prometheus"]["token_shares_all_series"], laptop_requests(rows)      # shares of the tokens
    served = [sum(share > 0 for share in shares.get(tier, {}).values()) for tier in ("small", "mid")]
    could = [min(pods, sum(r["tier"] == tier for r in asked)) for tier, pods in zip(("small", "mid"), run["pools"])]
    found = ((late > 1000.0, "the load generator fell behind"),
             (not all(k["ok"] for k in run["posture"]["knobs"].values()), "the knobs did not read back"),
             (served != could, f"{served} pods got load and not {could}"),
             (not (run["ac_power"] and run["ac_power_end"]), "the laptop was not on mains power"),
             (clock["steady_share"] < 0.95, "the clock was not steady"),
             (clock["user_cores"] > 0.6 or clock["host_cores"] > 1.7, "the laptop was not quiet"))
    return [why for bad, why in found if bad]


def wp11c(runs: Path, cells: Path, predictions: Path, old: Path) -> Test:
    said = {p["cell"]: p for p in read_json(predictions)["predictions"]}
    before = {p["cell"]: p for p in read_json(old)["predictions"]}
    out, left_out, objections = {}, [], []
    for number in (c["cell"] for c in read_json(cells)["cells"]):
        p, measured = said[number], []
        for folder in sorted((runs / f"cell{number:02d}").glob("run*")):
            rows, run = read_rows(folder / "k6-samples.csv.gz"), read_json(folder / "run.json")
            against = laptop_objections(rows, run, read_json(folder / "check.json"))
            objections += [f"cell {number}, {folder.name}: {x}" for x in against]
            measured.append(laptop_attainment(laptop_requests(rows), p["slo_ms"]))
        if measured:
            out[number] = Cell(tuple(measured), {
                "batches": p["attainment"], "wp11b": before[number]["attainment"],
                **{f: p[f]["attainment"] for f in ("steps", "apart", "requests_drawn")}})
        else:
            left_out.append(f"cell {number}")
    return Test("WP11c", WP11C_FORMS, ("batches", "steps"), out, left_out, objections)


# --- the GPU test ----------------------------------------------------------------------------------------------------

def kept_its_times(rows: Rows) -> bool:
    return sum(float(r["start_s"]) - float(r["due_s"]) <= SENT_WITHIN_S for r in rows) >= SENT_SHARE * len(rows)


def card_attainment(rows: Rows, limit_s: float, warmup_s: float) -> float:
    scored = [r for r in rows if float(r["due_s"]) >= warmup_s]
    return sum(not r["error"] and float(r["end_s"]) - float(r["due_s"]) <= limit_s for r in scored) / len(scored)


def by_the_tests_program(design: Mapping) -> Forgetting:
    """What the form that forgets says about a cell in a session's folder, worked out by the GPU test's program."""
    sys.path[:0] = [str(HERE.parent / "gpu"), str(HERE.parent / "validation")]
    import gpu_fit
    import gpu_score
    return lambda cell, own: gpu_score.forgetting(cell, own, gpu_fit.read_lengths(own.parent / "lengths.csv.gz"),
                                                  design["slo_s"])["attainment"]


def gpu(runs: Path, cells: Path, forgetting: Forgetting | None = None) -> Test:
    design = read_json(cells)
    forgets = forgetting or by_the_tests_program(design)
    out, left_out = {}, []
    for cell in design["cells"]:
        name, measured, said = f"cell{cell['cell']:02d}", [], []
        for session in range(len(design["sessions"])):
            own = runs / f"session{session}" / cell["tier"]
            rows = read_rows(own / f"{name}.csv.gz")
            if not kept_its_times(rows):
                left_out.append(f"cell {cell['cell']} in session {session}")
                continue
            p = read_json(own / "predictions.json")[name]
            measured.append(card_attainment(rows, design["slo_s"], design["warmup_s"]))
            said.append({"forgets": forgets(cell, own),
                         **{f: p[f]["attainment"] for f in ("batches", "steps", "static")}})
        if measured:
            out[cell["cell"]] = Cell(tuple(measured), {f: statistics.fmean(x[f] for x in said) for f in GPU_FORMS})
    return Test("The GPU test", GPU_FORMS, ("batches", "steps", "forgets"), out, left_out, [])


# --- the agreement ---------------------------------------------------------------------------------------------------

def error_of(predicted: float, measured: float) -> float:
    if measured == 0.0:
        return 0.0 if predicted == 0.0 else math.inf
    return abs(predicted - measured) / measured


def agreement(cells: Collection[Cell], form: str) -> tuple[float, float]:
    """The median absolute percentage error of attainment over the cells, and Spearman's rank correlation."""
    pairs = [(c.predicted[form], statistics.fmean(c.measured)) for c in cells]
    said, seen = zip(*pairs)
    return statistics.median(error_of(p, m) for p, m in pairs), statistics.correlation(said, seen, method="ranked")


def meets(test: Test, form: str) -> bool:
    error, rank = agreement(test.cells.values(), form)
    return error <= ERROR_MAX and rank >= RANK_MIN


def middle(values: Iterable[float]) -> tuple[float, float]:
    """The middle 95% of the draws."""
    v = sorted(values)
    return v[round(0.025 * (len(v) - 1))], v[round(0.975 * (len(v) - 1))]


def intervals(test: Test, form: str) -> tuple[tuple[float, float], tuple[float, float]]:
    rng, cells = random.Random(SEED), list(test.cells.values())
    errors, ranks = zip(*(agreement(rng.choices(cells, k=len(cells)), form) for _ in range(DRAWS)))
    return middle(errors), middle(ranks)


# --- against the scorer's report -------------------------------------------------------------------------------------

def differences(test: Test, report: str) -> list[str]:
    lines = report.splitlines()
    rows = [[c.strip() for c in x.strip("|").split("|")] for x in lines if x.startswith("| attainment |")]
    theirs = [tuple(r[1:4]) for r in rows]
    ours = [(str(len(test.cells)), f"{e:.1%}", f"{r:+.2f}")
            for e, r in (agreement(test.cells.values(), f) for f in test.forms)]
    out = [f"{f}: here {a}, in the report {b}" for f, a, b in zip(test.forms, ours, theirs) if a != b]
    if len(theirs) != len(ours):
        out.append(f"{len(ours)} forms here, {len(theirs)} in the report")
    for form in test.targets:
        said = [x.endswith("Both targets met.") for x in lines if x.startswith(f"**{form}**: ")]
        if said != [meets(test, form)]:
            out.append(f"{form}: both targets met is {meets(test, form)} here, {said} in the report")
    memory = [x.endswith(": supported.") for x in lines if x.startswith("**Memory matters on these cards**")]
    if "forgets" in test.targets and memory != [test.memory_matters]:
        out.append(f"memory matters is {test.memory_matters} here, {memory} in the report")
    return out


def text_of(test: Test, apart: Sequence[str], report: str) -> str:
    count = sum(len(c.measured) for c in test.cells.values())
    out = [f"# {test.title}, counted a second time", "",
           "Generated by `testbed/validation_recount/cells_recount.py` from the raw requests. It decides nothing: the "
           f"verdicts are those of `{report}`.", "",
           f"{len(test.cells)} cells, {count} runs that count. Left out: {', '.join(test.left_out) or 'none'}. The "
           f"protocol's reasons against a run, looked for again: {'; '.join(test.objections) or 'none found'}.", "",
           "| form | median absolute error of attainment [95%] | rank correlation [95%] | both targets met |",
           "|---|---|---|---|"]
    for form in test.forms:
        (error, rank), ((a, b), (c, d)) = agreement(test.cells.values(), form), intervals(test, form)
        verdict = ("yes" if meets(test, form) else "no") if form in test.targets else "no verdict"
        out.append(f"| `{form}` | {error:.1%} [{a:.1%}, {b:.1%}] | {rank:+.2f} [{c:+.2f}, {d:+.2f}] | {verdict} |")
    if "forgets" in test.targets:
        out += ["", f"Memory matters on these cards: {'supported' if test.memory_matters else 'not supported'}."]
    return "\n".join([*out, "", "## Against the scorer's report", "", *([f"- {x}" for x in apart] or [SAME]), ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="test", required=True)
    for name, inputs in (("wp11c", ("runs", "cells", "predictions", "old")), ("gpu", ("runs", "cells"))):
        p = sub.add_parser(name)
        p.set_defaults(inputs=inputs)
        for x in (*inputs, "report", "out"):
            p.add_argument(f"--{x}", type=Path, required=True)
    args = ap.parse_args(argv)
    test = {"wp11c": wp11c, "gpu": gpu}[args.test](**{x: getattr(args, x) for x in args.inputs})
    apart = differences(test, args.report.read_text(encoding="utf-8"))
    text = text_of(test, apart, args.report.name)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 1 if apart or test.objections else 0


if __name__ == "__main__":
    sys.exit(main())
