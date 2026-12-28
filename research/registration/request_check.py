"""H10 once more with every request followed by itself (programme 2, a check of H10; CHECK_REQUESTS.md).

H10 compared the controllers on a plant that remembers what waits and leaves chance out (research/plant2/
memory_plant.py). WP11c then found that this way of serving does not hold on the testbed, and that the model does which
follows every request and in which a new prompt holds up its server. Here H10's runs are made again on a plant with the
rules of that model (research/plant2/request_plant.py). Workloads, demands, arms, configurations and the ten tests are
H10's, taken from memory_design.json and MEMORY_DRAW.json. Only the arms that the tests name are run. Nothing is tuned
again.

    python request_check.py run --out requests/parts          # in parts; a part that is there is not run again
    python request_check.py join --parts requests/parts --out requests
    python request_check.py score --runs requests --out requests/SCORE.md
    python request_check.py run --looked-at 8 --out DIR       # before the protocol: workloads that H10 did not use
    python request_check.py run --looked-at 8 --reading 0 --out DIR     # and with prompts that hold up nobody
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Mapping, Sequence

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "plant2")]
import memory_campaign as h10  # noqa: E402
import memory_score  # noqa: E402
import request_fixed  # noqa: E402
import request_plant  # noqa: E402

h9 = h10.h9
PARTS = 50
POPULATION = h10.OUT / h9.POPULATION


def named_arms(design: Mapping) -> list[tuple[str, str]]:
    """Every (setting, arm) that a test of the design needs, in the design's order."""
    needed = {(setting, arm) for test in design["tests"].values() for contrast in test["contrasts"]
              for setting, arms in contrast.items() for arm in arms}
    return [(s, arm) for s, of in design["settings"].items() for arm in of["arms"] if (s, arm) in needed]


def jobs(design: Mapping) -> list[dict]:
    """H10's own jobs, those of the named arms; the workloads are those of its record, which its draw made."""
    master = h9.small_draw.load(h10.PROTOCOL, h10.DRAW)["master_seed"]
    workloads, named = json.loads(POPULATION.read_text(encoding="utf-8"))["workloads"], set(named_arms(design))
    return [j for j in h9.jobs(master, design, workloads) if (j["setting"], j["arm"]) in named]


def looked_at(design: Mapping, n: int, reading: float = 1.0) -> list[dict]:
    """The same arms on the first `n` of the workloads that H10's exploration had looked at; the prompts hold up their
    server for `reading` times as long as in the check."""
    named, every = set(named_arms(design)), h10.explored_jobs(design)
    first = list(dict.fromkeys(j["workload"] for j in every))[:n]
    return [{**j, "reading": reading} for j in every
            if (j["setting"], j["arm"]) in named and j["workload"] in first]


def run(job: Mapping, design: Mapping) -> dict:
    """One run of H10 on the plant that follows every request; or the J of the best fixed plan there."""
    condition, reading = h9.condition_of(design, job["setting"]), job.get("reading", 1.0)
    spec = dataclasses.replace(h9.knobs.run_of(condition, job["workload"]), seed=job["seed"])
    if job["arm"] == h10.STATIC:
        return {**job, "J": request_fixed.best_fixed(spec, condition.load, reading), "error": ""}
    h10.memory_planner.register()
    params = design["settings"][job["setting"]]["arms"][job["arm"]]
    with request_plant.installed(condition.load, reading), h9.knobs.planners_of(condition, None):
        result = h9.knobs.arms.execute(job["arm"], params, dataclasses.replace(spec, store_timeseries=True),
                                       condition.budget)
    scores = h9.knobs.protocol.objective(result["metrics"], result["tenants"], condition.quality)
    return {**job, **scores, **{k: result["metrics"][k] for k in h9.METRICS}, "error": ""}


def run_or_error(job: Mapping, design: Mapping) -> dict:
    try:
        return run(job, design)
    except Exception as exc:                    # recorded in the row, never run again, as in H10
        return {**job, "J": math.nan, "error": f"{type(exc).__name__}: {exc}"}


def is_whole(path: Path, own_jobs: Sequence[Mapping]) -> bool:
    """Whether a part is there with all of its runs. A power cut can leave a file that cannot be read."""
    try:
        return len(memory_score.h9.read_runs(path.parent)) == len(own_jobs)
    except (OSError, EOFError, ValueError, zlib.error):
        return False


def run_parts(todo: Sequence[dict], design: Mapping, out: Path, parts: int, processes: int,
              population: Path | None) -> None:
    """Every part that is not there yet; a part is written when all of its runs are done. The search for the best
    fixed plan takes longest and comes first, so that no core waits for it at the end; `join` restores the order."""
    out.mkdir(parents=True, exist_ok=True)
    own = {"initializer": h9.wp14.use_population, "initargs": (str(population),)} if population else {}
    with ProcessPoolExecutor(processes, **own) as pool:
        for k in range(parts):
            path, begun = out / f"part{k:02d}" / h9.RUNS, time.time()
            own_jobs = sorted(h10.part_of(list(todo), f"{k}/{parts}"), key=lambda job: job["arm"] != h10.STATIC)
            if is_whole(path, own_jobs):
                continue
            rows = pd.DataFrame(list(pool.map(run_or_error, own_jobs, [design] * len(own_jobs))))
            path.parent.mkdir(exist_ok=True)
            h9.knobs.write_csv(rows, path)
            print(f"{time.strftime('%H:%M:%S')} part {k + 1} of {parts}: {len(rows)} runs, "
                  f"{int((rows.error != '').sum())} failed, {(time.time() - begun) / 60:.1f} min", flush=True)


def beside(runs: pd.DataFrame, before: pd.DataFrame) -> list[str]:
    """Every arm's mean J on both plants, over the workloads in which no run failed."""
    done = memory_score.h9.complete(runs)
    keys = ["setting", "arm", "workload"]
    both = done.merge(before[[*keys, "J"]], on=keys, suffixes=("", "_steps"), validate="one_to_one")
    out = ["| setting | arm | mean J, step law (H10) | mean J, every request | difference | rank correlation of J "
           "over the workloads |", "|---|---|---:|---:|---:|---:|"]
    for (setting, arm), g in both.groupby(["setting", "arm"], sort=False):
        a, b = g.J_steps.mean(), g.J.mean()
        out.append(f"| {setting} | {memory_score.tables.LABEL[arm]} | {a:.4f} | {b:.4f} | {100 * (b / a - 1):+.1f}% | "
                   f"{g.J.corr(g.J_steps, method='spearman'):+.3f} |")
    return [*out, ""]


def report(runs: pd.DataFrame, design: Mapping, before: pd.DataFrame, where: str) -> str:
    found, first = (memory_score.h9.score(rows, design) for rows in (runs, before))
    same = [name for name in found if found[name]["supported"] == first[name]["supported"]]
    return "\n".join([
        "# H10 with every request followed by itself", "",
        f"Written by `research/registration/request_check.py`. {where} {memory_score.opening(runs)}", "",
        f"**{len(same)} of the {len(found)} claims come out as in H10**"
        + ("." if len(same) == len(found) else ", all but " + ", ".join(n for n in found if n not in same) + "."), "",
        "## Tests", "", f"H10's tests as they are: one-sided t tests over the workloads, Holm's correction over the "
        f"{len(found)}, alpha {design['alpha']:g}.", "", *memory_score.h9.test_table(found),
        "## Both plants (no test)", "", *beside(runs, before)])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="what", required=True)
    go, join, score = (sub.add_parser(name) for name in ("run", "join", "score"))
    go.add_argument("--looked-at", type=int, default=0, help="this many workloads of H10's exploration instead")
    go.add_argument("--reading", type=float, default=1.0, help="of these only: how long prompts hold up a server")
    go.add_argument("--processes", type=int, default=7)
    go.add_argument("--in-parts", type=int, default=PARTS)
    join.add_argument("--parts", type=Path, required=True)
    score.add_argument("--runs", type=Path, required=True)
    for each in (go, join, score):
        each.add_argument("--out", type=Path, required=True)
    args, design = ap.parse_args(argv), h10.load_design()
    if args.what == "run":
        if args.reading != 1.0 and not args.looked_at:
            ap.error("the check itself has the prompts of its protocol; --reading needs --looked-at")
        todo = looked_at(design, args.looked_at, args.reading) if args.looked_at else jobs(design)
        run_parts(todo, design, args.out, args.in_parts, args.processes, None if args.looked_at else POPULATION)
    elif args.what == "join":
        rows = h10.joined(sorted(args.parts.glob(f"*/{h9.RUNS}")), jobs(design))
        h9.knobs.write_csv(rows, args.out / h9.RUNS)
        print(f"{len(rows)} runs, {int((rows.error != '').sum())} failed")
    else:
        runs, before = memory_score.h9.read_runs(args.runs), memory_score.h9.read_runs(h10.OUT)
        memory_score.h9.check_coverage(runs, jobs(design))
        text = report(runs, design, before, "The protocol is `research/registration/CHECK_REQUESTS.md`; the runs are "
                      f"in `{args.runs.name}/{h9.RUNS}`.")
        args.out.write_text(text, encoding="utf-8", newline="\n")
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
