"""The GPU cells against their predictions (programme 2, WP19 step 2; PROTOCOL_GPU.md).

A run is one cell in one session (gpu_session.py). It counts if its client sent 99% of the requests within LATE_S of
their time. Latency runs from a request's own time to the end of its answer, and a request without an answer is late.
A cell's measured value is the mean over its runs that count, its predicted value the mean over the same sessions'
predictions, each of which was made on that session's machine before its first cell.

Targets, WP11's, unchanged: on attainment, a median absolute error of at most 25% and a rank correlation of at least
0.8, for the primary and for the declared secondary. Memory matters on these cards if the secondary meets both and
the same form without its memory (gpu_predict.by_fresh_steps, computed here from the same loops) does not. Intervals:
percentile bootstrap over the cells.

Before it scores, it does every session's preparation again from the record (gpu_session.prepare) and refuses a
session whose predictions do not come out as they were written.

    python gpu_score.py --design cells.json --runs runs --report GPU_VALIDATION.md
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "validation"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import gpu_cells  # noqa: E402
import gpu_fit  # noqa: E402
import gpu_load  # noqa: E402
import gpu_predict  # noqa: E402
import gpu_session  # noqa: E402
import score  # noqa: E402
import score_queue  # noqa: E402

LATE_S = 0.1
SAME = 1e-6                  # relative: the last digits of a least-squares fit differ between machines
FORMS = {"batches": "Primary: every request, batch after batch",
         "steps": "Declared secondary: the same laws on counts per 10 s step",
         "forgets": "Compared: the secondary, every step starting empty",
         "static": "Descriptive: the simulator's registered step form"}
WITH_TARGETS = ("batches", "steps", "forgets")
METRICS = ("mean_latency_s", "p95_latency_s", "attainment", "throughput_rps")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_run(path: Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def measure(rows: Sequence[Mapping], slo_s: float, warmup_s: float, duration_s: float) -> dict:
    """One run's metrics, and the share of its requests sent on time."""
    prompt = np.mean([float(r["start_s"]) - float(r["due_s"]) <= LATE_S for r in rows])
    scored = [r for r in rows if float(r["due_s"]) >= warmup_s]
    answered = sorted(float(r["end_s"]) - float(r["due_s"]) for r in scored if not r["error"])
    return {"sent_on_time": float(prompt), "requests": len(scored), "failed": len(scored) - len(answered),
            "mean_latency_s": float(np.mean(answered)), "p95_latency_s": score.quantile(answered, 0.95),
            "attainment": sum(x <= slo_s for x in answered) / len(scored),
            "throughput_rps": len(answered) / (duration_s - warmup_s)}


def the_same(a: Any, b: Any) -> bool:
    if isinstance(a, Mapping):
        return isinstance(b, Mapping) and a.keys() == b.keys() and all(the_same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(map(the_same, a, b))
    if isinstance(a, float) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=SAME, abs_tol=SAME)
    return bool(a == b)


def check_session(design: Mapping, folder: Path, number: int, days: Mapping,
                  replications: int = gpu_predict.REPLICATIONS) -> None:
    """The law, the schedules and the predictions of the session, made again from its loops."""
    lengths = gpu_fit.read_lengths(folder / "lengths.csv.gz")
    cells = {c["cell"]: c for c in design["cells"]}
    for tier, order in design["sessions"][number]:
        own = folder / tier
        with tempfile.TemporaryDirectory() as name:
            again = Path(name)
            for loop in ("loops.json", *(f"{x}{end}.csv.gz" for x in read_json(own / "loops.json")
                                         for end in ("", "_batches"))):
                shutil.copy(own / loop, again / loop)
            gpu_session.prepare(design, [cells[n] for n in order], days, again, lengths, replications)
            for made in ("parameters.json", "predictions.json"):
                if not the_same(read_json(own / made), read_json(again / made)):
                    raise SystemExit(f"{own / made} does not follow from the session's loops")
            for n in order:
                old, new = (gpu_load.read_schedule(gpu_load.schedule_file(x, n)) for x in (own, again))
                if old != new:
                    raise SystemExit(f"{own}: cell {n} had another schedule than its loops give")


def forgetting(cell: Mapping, own: Path, lengths: gpu_fit.Lengths, slo_s: float) -> dict:
    p = read_json(own / "parameters.json")
    return gpu_predict.by_fresh_steps(cell, gpu_predict.asks_of(cell, own, lengths), p["pools"][str(cell["replicas"])],
                                      p["slots"], slo_s)


def by_cell(design: Mapping, runs: Path) -> tuple[dict[int, dict], list[str]]:
    """Every cell's measured and predicted values, means over its runs that count, and the runs that do not."""
    out, left_out = {}, []
    lengths = [gpu_fit.read_lengths(runs / f"session{i}" / "lengths.csv.gz") for i in range(len(design["sessions"]))]
    for c in design["cells"]:
        name, each = gpu_load.cell_name(c["cell"]), []
        for number in range(len(design["sessions"])):
            own = runs / f"session{number}" / c["tier"]
            run = measure(read_run(own / f"{name}.csv.gz"), design["slo_s"], design["warmup_s"], design["duration_s"])
            if run["sent_on_time"] >= 0.99:
                each.append((run, {**read_json(own / "predictions.json")[name],
                                   "forgets": forgetting(c, own, lengths[number], design["slo_s"])}))
            else:
                left_out.append(f"{name} in session {number}")
        if each:
            out[c["cell"]] = {
                "measured": {m: float(np.mean([run[m] for run, _ in each])) for m in METRICS},
                **{f: {m: float(np.mean([p[f][m] for _, p in each])) for m in METRICS} for f in FORMS},
                "failed": sum(run["failed"] for run, _ in each),
                "each": [(run["attainment"], *(p[f]["attainment"] for f in FORMS)) for run, p in each]}
    return out, left_out


def score_all(cells: Mapping[int, Mapping], targets: Mapping) -> dict:
    agree = {f: {m: score.agreement([(x[f][m], x["measured"][m]) for x in cells.values()]) for m in METRICS}
             for f in FORMS}
    return {"agreement": agree,
            "verdicts": {f: score_queue.verdict(agree[f]["attainment"], targets) for f in WITH_TARGETS}}


def memory_matters(verdicts: Mapping[str, Mapping[str, bool]]) -> bool:
    return bool(verdicts["steps"]["both"] and not verdicts["forgets"]["both"])


def drift(runs: Path, design: Mapping) -> list[str]:
    """After the cells, the speed of a lone request and of full batches, 1 being the session's own law."""
    out = ["| session | pool | loop | replica | in flight | speed |", "|---:|---|---|---:|---:|---:|"]
    for number, models in enumerate(design["sessions"]):
        lengths = gpu_fit.read_lengths(runs / f"session{number}" / "lengths.csv.gz")
        for tier, _ in models:
            own = runs / f"session{number}" / tier
            p = read_json(own / "parameters.json")
            loops, _ = gpu_fit.read_loops(own, lengths, p["slots"], "after.json")
            for at in loops:
                row = gpu_fit.loop_row(at, p["pools"][str(at.replicas)]["law"])
                out.append(f"| {number} | {tier} x{at.replicas} | {at.loop} | {at.replica} | {at.in_flight} | "
                           f"{row['speed']:.3f} |")
    return out


def machine_lines(runs: Path, design: Mapping) -> list[str]:
    out = []
    for number, models in enumerate(design["sessions"]):
        folder = runs / f"session{number}"
        meta = read_json(folder / "meta.json")
        env = meta["environment"]
        said = "; ".join(f"`{k}`: {v['said'] or 'done'}" for k, v in meta["clock"].items())
        out += [f"### Session {number}", "",
                f"vLLM {env['vllm']} (`{meta['engine']}`), torch {env['torch']}, {env['cpus']} processors, "
                f"{'; '.join(env['gpus'])}. Commit `{env['commit'][:7]}`. Asked to hold the cards' clock, the driver "
                f"answered: {said}.", ""]
        for tier, _ in models:
            p = read_json(folder / tier / "parameters.json")
            out += [*gpu_fit.law_table(tier, p), "", f"{p['failed']} requests of the loops failed. SHA-256 of the "
                    f"predictions, as the session printed it before its first cell: "
                    f"`{meta['runs'][tier]['predictions_sha256']}`.", ""]
    return out


def report(design: Mapping, cells: Mapping[int, Mapping], left_out: Sequence[str], result: Mapping,
           runs: Path) -> str:
    t, planned = design["targets"], {c["cell"]: c for c in design["cells"]}
    number = sum(len(x["each"]) for x in cells.values())
    out = ["# WP19 step 2: the queue model against vLLM on real GPUs", "",
           "Generated by `testbed/gpu/gpu_score.py`. Protocol: `PROTOCOL_GPU.md`. Every session calibrated its own "
           "cards and wrote its predictions before its first cell; they were computed again from its loops and came "
           f"out the same. {len(cells)} cells, {number} runs that count, {len(left_out)} left out"
           f"{': ' + ', '.join(left_out) if left_out else ''}. On time: within {design['slo_s']:g} s.", "",
           "## Verdicts", "", *(x for f in WITH_TARGETS for x in (score_queue.verdict_line(f, result, t), "")),
           "**Memory matters on these cards** (`steps` meets both targets, `forgets` does not): "
           f"{'supported' if memory_matters(result['verdicts']) else 'not supported'}.", ""]
    for f, title in FORMS.items():
        used = t if f in WITH_TARGETS else {**t, "metrics_with_targets": []}
        out += [f"## {title}", "", *score.table_rows(result["agreement"][f], used), ""]
    out += ["## Per cell", "", "Attainment, one number per session, and the mean latency in seconds.", "",
            f"| cell | pool | load | stream | measured | {' | '.join(FORMS)} | mean s | batches | steps | failed |",
            "|---:|---|---:|---|" + "---:|" * 9]
    for k, x in cells.items():
        c, shown = planned[k], [", ".join(f"{a:.3f}" for a in column) for column in zip(*x["each"])]
        means = " | ".join(f"{x[f]['mean_latency_s']:.2f}" for f in ("measured", "batches", "steps"))
        out.append(f"| {k} | {c['tier']} x{c['replicas']} | {c['load']:.2f} | {c['stream']} | {' | '.join(shown)} | "
                   f"{means} | {x['failed']} |")
    return "\n".join([*out, "", "## The sessions", "", *machine_lines(runs, design),
                      "## Did the cards drift?", "", *drift(runs, design), ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--design", type=Path, required=True)
    ap.add_argument("--runs", type=Path, required=True, help="a folder per session, gpu_session.py's output")
    ap.add_argument("--report", type=Path, required=True)
    args = ap.parse_args(argv)
    design = read_json(args.design)
    days, _ = gpu_cells.streams()
    for number in range(len(design["sessions"])):
        check_session(design, args.runs / f"session{number}", number, days)
    cells, left_out = by_cell(design, args.runs)
    text = report(design, cells, left_out, score_all(cells, design["targets"]), args.runs)
    args.report.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
