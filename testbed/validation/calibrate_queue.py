"""Short calibration of the queue model on the testbed (programme 2, WP11c).

WP11's calibration (calibrate.py) measured each tier alone and fitted the
simulator's congestion form to ten load levels. The queue model (queue_sim.py)
needs other things: what a request takes alone, how fast a pod runs with k of
its four slots taken, and how much the pods of one host slow each other. Every
point is a closed loop of real prompts sent straight to the tiers' balanced
ports, as WP11's capacity runs were:

  alone      one worker, one request at a time, at the start and at the end
  slots      2, 3 and 4 workers on one pod: that many slots taken
  full       FULL_PER_POD workers per pod (every slot taken, requests waiting)
             for every pool size of the design (cells.py), its tier alone
  together   both tiers full at once, for each of the design's pool pairs

The prompts are cell_schedules.py's calibration prompts (LMSYS first turns
from offset 100,000), which no cell uses. One CSV row per request: its loop,
its start and end on the client's clock, and the server's own token counts and
times. Before every point the pools are set through the actuator, every pod is
ready and no model server holds a request. A first loop warms the processor up
and is not used. The processor's clock is held and recorded all the time, and
so is what Windows itself takes from the processor (host_clock.py): a loop
during which the clock left its limit or the laptop was not quiet is measured
again, up to ATTEMPTS times, and meta.json names what was replaced.
Parameters are fitted by queue_fit.py. `--points` repeats some of the points
later, with the same prompts, to see whether the host's speed has changed.

    python calibrate_queue.py --prompts ../out/calibration_prompts.json --out calibration_v3
    python calibrate_queue.py --prompts ../out/calibration_prompts.json --out calibration_v3_after \
        --points warm small_alone_last mid_alone_last
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import sys
import threading
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
TESTBED = HERE.parent
for p in (HERE, TESTBED / "measure"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import host_clock  # noqa: E402
import load_curve  # noqa: E402

SLOTS = load_curve.SLOTS
FULL_PER_POD = 2 * SLOTS
ALONE_N = 30             # requests of an "alone" point, measured twice
SLOTS_S = 240.0          # seconds a "slots" loop keeps sending
FULL_S = 300.0           # the same for "full" and "together"
ATTEMPTS = 3
SETTLE_S = 20.0          # its first seconds are not used
REQUEST_TIMEOUT_S = 600.0
PORT = {"small": 30091, "mid": 30092}
DEPLOYMENT = {"small": "llama-small", "mid": "llama-mid"}
FIELDS = ("point", "tier", "worker", "i", "start_s", "end_s", "prompt_n", "prompt_ms", "predicted_n",
          "predicted_ms", "error")

Send = Callable[[str], tuple[float, dict]]
ClockOf = Callable[[float, float], dict | None]


@dataclass(frozen=True)
class Point:
    name: str
    kind: str                       # warm | alone | slots | full | together
    pools: tuple[int, int]          # (small, mid) pods
    workers: Mapping[str, int]      # tier -> closed-loop workers
    seconds: float | None = None    # None: ALONE_N requests per worker

    @property
    def window(self) -> tuple[float, float] | None:
        """Seconds of the loop in which its speed is measured (None: every request counts)."""
        return None if self.seconds is None else (SETTLE_S, self.seconds)


def full(name: str, kind: str, pools: tuple[int, int], tiers: Sequence[str]) -> Point:
    pods = dict(zip(("small", "mid"), pools))
    return Point(name, kind, pools, {t: FULL_PER_POD * pods[t] for t in tiers}, FULL_S)


def plan() -> tuple[Point, ...]:
    """Every point in the order it is measured."""
    both = ("small", "mid")
    alone = {t: {n: Point(f"{t}_alone_{n}", "alone", (1, 1), {t: 1}) for n in ("first", "last")} for t in both}
    slots = [Point(f"{t}_slots_{k}", "slots", (1, 1), {t: k}, SLOTS_S) for t in both for k in (2, 3, SLOTS)]
    return (
        Point("warm", "warm", (1, 1), {"small": FULL_PER_POD, "mid": FULL_PER_POD}, 60.0),
        alone["small"]["first"], alone["mid"]["first"], *slots,
        full("small_r1", "full", (1, 1), ["small"]), full("mid_r1", "full", (1, 1), ["mid"]),
        full("together_1_1", "together", (1, 1), both),
        full("small_r2", "full", (2, 1), ["small"]), full("together_2_1", "together", (2, 1), both),
        full("small_r3", "full", (3, 1), ["small"]), full("together_3_1", "together", (3, 1), both),
        full("mid_r2", "full", (1, 2), ["mid"]), full("together_1_2", "together", (1, 2), both),
        alone["small"]["last"], alone["mid"]["last"],
    )


def chosen(names: Sequence[str] | None) -> tuple[Point, ...]:
    """The plan's points of these names, in the plan's order; the whole plan for None."""
    points = plan()
    if unknown := set(names or ()) - {p.name for p in points}:
        raise SystemExit(f"no such point: {', '.join(sorted(unknown))}")
    return points if names is None else tuple(p for p in points if p.name in names)


@dataclass
class Rows:
    rows: list[dict] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, row: dict) -> None:
        with self.lock:
            self.rows.append(row)


def one_worker(point: Point, tier: str, worker: int, send: Send, t0: float, rows: Rows) -> None:
    """A closed loop: the next request goes out when the last one is answered."""
    i = 0
    while (i < ALONE_N) if point.seconds is None else (time.perf_counter() - t0 < point.seconds):
        start = time.perf_counter() - t0
        row = {"point": point.name, "tier": tier, "worker": worker, "i": i, "start_s": round(start, 4), "error": ""}
        try:
            _, body = send(f"{point.name}-{tier}-{worker}-{i}")
            row.update(load_curve.timing_fields(body))
        except (urllib.error.URLError, OSError) as err:
            row["error"] = type(err).__name__
        rows.add({**row, "end_s": round(time.perf_counter() - t0, 4)})
        i += 1


def measure(point: Point, senders: Mapping[str, Send]) -> list[dict]:
    """Every request of one point, its loops started together."""
    rows = Rows()
    loops = [(tier, w) for tier, n in point.workers.items() for w in range(n)]
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=len(loops)) as pool:
        for job in [pool.submit(one_worker, point, tier, w, senders[tier], t0, rows) for tier, w in loops]:
            job.result()
    return sorted(rows.rows, key=lambda r: (r["tier"], r["end_s"]))


def write_rows(path: Path, rows: Sequence[Mapping]) -> None:
    """gzip with mtime 0, so the bytes depend on the content only."""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n", restval="")
    w.writeheader()
    w.writerows(rows)
    with path.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as f:
        f.write(buf.getvalue().encode("utf-8"))


def describe(point: Point) -> dict:
    return {**asdict(point), "window_s": point.window}


def trouble(point: Point, record: Mapping | None) -> str | None:
    """Why this measurement of the point is none, if so. The warm-up is not used, so nothing is asked of it."""
    return None if point.kind == "warm" else host_clock.problem(record)


def attempt(point: Point, senders: Mapping[str, Send], prepare: Callable[[Point], None],
            clock: ClockOf) -> tuple[list[dict], dict]:
    """One measurement of a point: its requests, and what goes into the record about it."""
    prepare(point)
    t0 = time.time()
    rows = measure(point, senders)
    failed = sum(1 for r in rows if r["error"])
    record = clock(t0, time.time())
    print(f"{point.name}: {len(rows)} requests, {failed} failed, {time.time() - t0:.0f} s", flush=True)
    return rows, {**describe(point), "started_unix": t0, "took_s": round(time.time() - t0, 1), "requests": len(rows),
                  "failed": failed, "clock": record}


def run(points: Sequence[Point], senders: Mapping[str, Send], prepare: Callable[[Point], None], out: Path,
        facts: Mapping, clock: ClockOf = lambda start, end: None) -> dict:
    """Measure the points in order; the files are rewritten after each, so a stop loses one point. `clock` says what
    the processor's record was between two times (host_clock.summary)."""
    out.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    meta: dict = {**facts, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "points": [], "replaced": [],
                  "slots": SLOTS, "full_per_pod": FULL_PER_POD, "alone_n": ALONE_N}
    for point in points:
        for more in reversed(range(ATTEMPTS)):
            new, about = attempt(point, senders, prepare, clock)
            why = trouble(point, about["clock"])
            if why is None or not more:
                break
            print(f"{point.name}: measured again, {why}", flush=True)
            meta["replaced"].append({**about, "problem": why})
        rows += new
        meta["points"].append(about)
        meta["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        write_rows(out / "requests.csv.gz", rows)
        (out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8", newline="\n")
    return meta


def testbed_prepare(log: Path) -> Callable[[Point], None]:
    """Pools through the actuator, every pod ready, no model server busy."""
    import run_cells

    act = run_cells.actuate
    bounds = act.Bounds.load(act.DEFAULT_BOUNDS)
    actuator = act.Actuator(bounds=bounds, kube=act.KubectlKube(bounds.namespace, context=run_cells.CONTEXT),
                            knobs=None, log=act.jsonl_logger(log))
    query = run_cells.prometheus_query(run_cells.PROMETHEUS)

    def prepare(point: Point) -> None:
        actuator.apply(act.Decision(step=None, t_s=0.0, replicas=dict(zip(("small", "mid"), point.pools))))
        run_cells.wait_ready(actuator)
        run_cells.wait_quiet(query)
    return prepare


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--prompts", type=Path, required=True, help="calibration prompts (cell_schedules.py)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--points", nargs="+", default=None, help="only these points of the plan (default: all)")
    args = ap.parse_args(argv)
    points = chosen(args.points)
    if (args.out / "meta.json").exists():
        raise SystemExit(f"{args.out} holds a calibration already; choose another folder")
    prompts = load_curve.schedule_prompts(str(args.prompts))
    senders = {t: load_curve.trace_requester(load_curve.http_post(f"http://127.0.0.1:{PORT[t]}"), prompts,
                                             REQUEST_TIMEOUT_S) for t in PORT}
    facts = {"host": load_curve.host_facts(), "prompts": len(prompts),
             "cluster": {t: load_curve.deployment_facts(DEPLOYMENT[t], "pf-testbed", "kind-polyforge-testbed")
                         for t in PORT}}
    mhz = host_clock.HELD_MHZ
    with host_clock.held(mhz), host_clock.Watch(args.out / "clock.csv") as watch:
        meta = run(points, senders, testbed_prepare(args.out / "actuator.jsonl"), args.out, facts,
                   lambda start, end: host_clock.summary(watch.between(start, end), mhz))
    unsteady = {p.name: x for p, about in zip(points, meta["points"]) if (x := trouble(p, about["clock"]))}
    print("\n".join([f"{name}: {x}" for name, x in unsteady.items()]
                    or [f"steady clock and quiet laptop in every loop, {len(meta['replaced'])} measured again"]))
    return 1 if unsteady or any(p["failed"] for p in meta["points"]) else 0


if __name__ == "__main__":
    sys.exit(main())
