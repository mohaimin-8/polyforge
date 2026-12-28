"""November's 32 live planner runs through the queue model (programme 2, exploratory).

WP11c tested the model on cells whose pods never change. In the runs of WP12 (testbed/wp12/) two planners moved the
pods and the caches' budgets every 10 to 60 s, on 16 demands. Their results were known when this was written, so it is
a test after the fact and no prediction. But nothing was fitted to them: the parameters are those that november.py
takes from November's calibration, and moving_pools.py reads what a change does from the testbed's configuration.

  moving    the model with the changes that the actuator wrote down
  at_once   the same, the proxy learning of a pod within 1 s: how much the age of the DNS's answers matters
  held      the pods of the load's start to its end: how much the changes matter
  apart     as `moving`, every pod on a processor of its own: what the pods' sharing of the host is worth
  forgets   the simulator with which WP12 was planned and registered; it forgets the requests that wait

    python moving_runs.py predict --out moving_runs.json            (needs the vectors of WP6)
    python moving_runs.py report --predictions moving_runs.json --out MOVING_RUNS.md
"""

from __future__ import annotations

import argparse
import dataclasses
import functools
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Mapping, NamedTuple, Sequence

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import cell_schedules as cs  # noqa: E402
import moving_pools as mp  # noqa: E402
import november  # noqa: E402
import predict_queue as pq  # noqa: E402
import prompt_tokens  # noqa: E402
import queue_fit  # noqa: E402
import score  # noqa: E402
from moving_pools import read_changes  # noqa: E402

WP12 = HERE.parent / "wp12"
PARAMETERS = HERE / "november_parameters.json"
TOKENS = (HERE / "prompt_tokens_known.csv.gz", HERE / "prompt_tokens_v3.csv.gz")
REGIMES, ARMS = ("high", "low"), ("joint", "per_knob")
METRICS = {"attainment": "attainment", "mean_latency_s": "mean latency"}
RESAMPLES = 10_000


class Form(NamedTuple):
    what: str
    moves: bool = True
    delays: mp.Delays = mp.Delays()
    shared: bool = True


SIMULATED = {"moving": Form("the pods as they came and went"),
             "at_once": Form("the same, the proxy learns of a pod within 1 s", delays=mp.Delays(1.0, 0.0)),
             "held": Form("the pods of the start, held to the end", moves=False),
             "apart": Form("as `moving`, but every pod on a processor of its own", shared=False)}
FORMS = {**{name: form.what for name, form in SIMULATED.items()},
         "forgets": "WP12's own simulator, as registered; it forgets the requests that wait"}


class Run(NamedTuple):
    regime: str
    pair: int
    arm: str
    schedule: int
    start_unix: float
    folder: Path

    def log(self) -> str:
        return (self.folder / "actuator.jsonl").read_text(encoding="utf-8")


class Row(NamedTuple):
    regime: str
    pair: int
    arm: str
    schedule: int
    measured: Mapping[str, float]
    said: Mapping[str, Mapping[str, float]]


class Differences(NamedTuple):
    measured: list[float]
    said: list[float]


class MovingCache(pq.Filling):
    """One run's cache: a partition per tenant, shut until its first budget comes."""

    def __init__(self, cell: pq.CellCache) -> None:
        super().__init__(cell)
        for tenant in self.caches:
            self.set_budget(tenant, 0, 0.0)

    def set_budget(self, tenant: str, mb: int, now: float) -> None:
        if tenant in self.caches:                        # a tenant without a request has no partition here
            self.caches[tenant].set_budget_bytes(mb * 2 ** 20, now)


def valid_runs(root: Path = WP12 / "runs") -> list[Run]:
    out = []
    for path in sorted(root.glob("*/pair*/*/attempt*/run.json")):
        r = json.loads(path.read_text(encoding="utf-8"))
        if r["valid"]:
            out.append(Run(r["regime"], r["k"], r["arm"], r["schedule"], r["start_unix"], path.parent))
    return out


def startup_times(runs: Sequence[Run]) -> list[float]:
    """From a decision to its new pods being Ready, of every growth that the actuator saw to its end."""
    records = (json.loads(line) for r in runs for line in r.log().splitlines() if line.strip())
    return [r["after_s"] for r in records if r["event"] == "ready" and r["direction"] == "up"]


@functools.lru_cache(maxsize=1)
def prompts() -> tuple[np.ndarray, list[str], np.ndarray]:
    meta = cs.wp6_meta_path()
    known = pd.read_parquet(meta, columns=["doc", "key_bytes"])
    return (np.load(str(meta).replace(".meta.parquet", ".f32.npy"), mmap_mode="r"), known["doc"].tolist(),
            known["key_bytes"].to_numpy())


def predict_run(job: tuple[Run, Sequence[float], int]) -> dict:
    """Every form's metrics of one run: the mean over replications, which both planners' runs of a demand share."""
    run, startups, replications = job
    table = cs.read_table(WP12 / "inputs" / f"cell{run.schedule}.csv.gz")
    fitted = json.loads(PARAMETERS.read_text(encoding="utf-8"))
    host, slo_s = queue_fit.host(fitted), november.slo_ms(fitted) / 1000
    tokens = {k: n for path in TOKENS for k, n in prompt_tokens.read(path).items()}
    answers = {t: p["answers"] for t, p in fitted["tiers"].items()}
    cell = pq.CellCache(table, *prompts(), {t: 1 for t in cs.TENANTS})
    first, changes, budgets = read_changes(run.log(), run.start_unix, startups)

    def once(form: Form, k: int) -> dict:
        rng = np.random.default_rng([pq.SEED, run.schedule, k])
        got = mp.simulate(pq.asks_of(table, tokens, answers, rng),
                          mp.pods_over_time(first, changes if form.moves else ()),
                          host if form.shared else dataclasses.replace(host, gamma=0.0), rng, MovingCache(cell),
                          budgets, form.delays)
        return {**pq.run_metrics(got.latency, got.hits, table, slo_s), "broken": got.broken}
    said = {}
    for name, form in SIMULATED.items():
        each = [once(form, k) for k in range(replications)]
        said[name] = {m: round(float(np.mean([x[m] for x in each])), 6) for m in each[0]}
    return {"regime": run.regime, "pair": run.pair, "arm": run.arm, "schedule": run.schedule, "said": said}


def read_rows(predictions: Mapping) -> list[Row]:
    """What was said beside what was measured, WP12's own registered numbers included."""
    runs = {(r.schedule, r.arm): r for r in valid_runs()}
    planned = {(p["schedule"], p["arm"]): p["predicted"]
               for p in json.loads((WP12 / "plans.json").read_text(encoding="utf-8"))["plans"]}
    out = []
    for p in predictions["runs"]:
        key = p["schedule"], p["arm"]
        samples = runs[key].folder / "k6-samples.csv.gz"
        real = {**score.measure_run(samples, predictions["slo_ms"], pq.SCORED_S),
                "failed": sum(r["status"] != "200" for r in score.read_k6_requests(samples))}
        forgets = {"attainment": planned[key]["attainment"], "mean_latency_s": float("nan")}
        out.append(Row(p["regime"], p["pair"], p["arm"], p["schedule"], real, {**p["said"], "forgets": forgets}))
    return out


def said_and_measured(rows: Sequence[Row], form: str, metric: str) -> tuple[np.ndarray, np.ndarray]:
    return np.array([r.said[form][metric] for r in rows]), np.array([r.measured[metric] for r in rows])


def median_error(rows: Sequence[Row], form: str, metric: str = "attainment") -> float:
    said, real = said_and_measured(rows, form, metric)
    return float(np.median(np.abs(said / real - 1.0)))


def rank_correlations(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Spearman's of every row; not a number where a row does not vary."""
    x, y = (stats.rankdata(v, axis=1) for v in (x, y))
    x, y = (v - v.mean(axis=1, keepdims=True) for v in (x, y))
    with np.errstate(invalid="ignore"):
        return (x * y).sum(axis=1) / np.sqrt((x ** 2).sum(axis=1) * (y ** 2).sum(axis=1))


def agreement(rows: Sequence[Row], form: str, metric: str) -> dict:
    """Median absolute error and rank correlation, with 95 % intervals over the demands (each has as many runs)."""
    said, real = said_and_measured(rows, form, metric)
    demands, place = np.unique([r.schedule for r in rows], return_inverse=True)
    own = np.argsort(place, kind="stable").reshape(len(demands), -1)
    drawn = own[np.random.default_rng(pq.SEED).integers(len(demands), size=(RESAMPLES, len(demands)))]
    drawn = drawn.reshape(RESAMPLES, -1)
    rhos = rank_correlations(said[drawn], real[drawn])
    known = rhos[np.isfinite(rhos)] if np.ptp(said) > 0 else np.array([np.nan])
    return {"runs": len(rows), "error": median_error(rows, form, metric), "bias": float(np.mean(said - real)),
            "error_ci": tuple(np.quantile(np.median(np.abs(said[drawn] / real[drawn] - 1.0), axis=1), [0.025, 0.975])),
            "spearman": float(rank_correlations(said[None], real[None])[0]),
            "spearman_ci": tuple(np.quantile(known, [0.025, 0.975]))}


def differences(rows: Sequence[Row], form: str) -> Differences:
    """Attainment of the planner per knob minus the joint planner's, on the same demand."""
    by = {(r.schedule, r.arm): r for r in rows}
    demands = sorted({r.schedule for r in rows})

    def gap(value) -> list[float]:
        return [value(by[d, "per_knob"]) - value(by[d, "joint"]) for d in demands]
    return Differences(gap(lambda r: r.measured["attainment"]), gap(lambda r: r.said[form]["attainment"]))


def agreement_rows(rows: Sequence[Row], metric: str) -> list[str]:
    out = [f"| {METRICS[metric]} | runs | median absolute error | 95% interval | rank correlation | 95% interval | "
           "mean of said minus measured |", "|---|---|---:|---|---:|---|---:|"]
    for where, some in (("high load", ("high",)), ("low load", ("low",)), ("all", REGIMES)):
        part = [r for r in rows if r.regime in some]
        for form in FORMS:
            if not part or np.isnan(part[0].said[form][metric]):
                continue
            a = agreement(part, form, metric)
            out.append(f"| {form} | {where}, {a['runs']} | {a['error']:.1%} | {a['error_ci'][0]:.1%} to "
                       f"{a['error_ci'][1]:.1%} | {a['spearman']:+.2f} | {a['spearman_ci'][0]:+.2f} to "
                       f"{a['spearman_ci'][1]:+.2f} | {a['bias']:+.3f} |")
    return [*out, ""]


def difference_rows(rows: Sequence[Row]) -> list[str]:
    out = ["| form | mean difference, measured | mean difference, said | correlation over the demands | "
           "typical miss of a difference |", "|---|---:|---:|---:|---:|"]
    for form in FORMS:
        d = differences(rows, form)
        r = np.corrcoef(d.measured, d.said)[0, 1] if np.ptp(d.said) > 0 else float("nan")
        miss = np.median(np.abs(np.subtract(d.said, d.measured)))
        out.append(f"| {form} | {np.mean(d.measured):+.3f} | {np.mean(d.said):+.3f} | {r:+.2f} | {miss:.3f} |")
    return [*out, ""]


def nearer(rows: Sequence[Row], form: str, other: str) -> int:
    """On how many runs `form` is nearer to the measured attainment than `other`."""
    def miss(r: Row, name: str) -> float:
        return abs(r.said[name]["attainment"] - r.measured["attainment"])
    return sum(miss(r, form) < miss(r, other) for r in rows)


def reading(rows: Sequence[Row]) -> list[str]:
    high, low = ([r for r in rows if r.regime == regime] for regime in REGIMES)
    error = {(form, name): f"{median_error(part, form):.1%}" for form in FORMS for name, part in (("high", high),
                                                                                                 ("low", low))}
    return ["- On high load the model that remembers the waiting requests misses the attainment by "
            f"{error['moving', 'high']}, the simulator that forgets them by {error['forgets', 'high']}. The first is "
            f"nearer on {nearer(high, 'moving', 'forgets')} of {len(high)} runs. With the pods held at the start's "
            f"number it misses by {error['held', 'high']}.",
            f"- On low load it is nearer on {nearer(low, 'moving', 'forgets')} of {len(low)} runs, and too slow: "
            f"{error['moving', 'low']}. With every pod on a processor of its own it misses by {error['apart', 'low']} "
            f"there, but by {error['apart', 'high']} on high load. November's calibration measured with full pods only "
            "how much pods slow each other down. For pods that are almost empty that law is too strong.",
            "- The same parameters on November's cells whose pods did not change: `KNOWN_CELLS_V3.md`.", ""]


def report(rows: Sequence[Row]) -> str:
    broken, failed = sum(r.said["moving"]["broken"] for r in rows), sum(r.measured["failed"] for r in rows)
    out = ["# The queue model on runs in which planners moved the pods", "",
           "Generated by `testbed/validation/moving_runs.py`. WP11c tested the model on cells whose pods never change. "
           f"These are the {len(rows)} live runs of WP12 (November), in which two planners moved the pods and the "
           "caches' budgets every 10 to 60 s. It is a test after the fact: the results of the runs were known. But "
           "nothing was fitted to them. The parameters come from November's calibration, which was made before the "
           "runs, and what a change does is read from the testbed's configuration (`moving_pools.py`).", "",
           *(f"- `{form}`: {what}." for form, what in FORMS.items()), "", "## Reading", "", *reading(rows),
           "## Agreement", "",
           "Intervals: bootstrap over the demands, both runs of a demand together.", "",
           *agreement_rows(rows, "attainment"), *agreement_rows(rows, "mean_latency_s"),
           "## The difference between the two planners", "",
           "Attainment of the planner per knob minus the joint planner's, on the same demand. The two did not differ "
           "in the runs, so this shows the size of the noise and not a skill.", "",
           *difference_rows(rows), "## Per run", "",
           f"Requests that failed, over all runs: {failed}. In the model {broken:.1f} break, because their pod went "
           "away with work left after its 20 s of grace.", "",
           f"| load | demand | planner | attainment measured | {' | '.join(FORMS)} | mean s measured | moving | "
           "held |",
           "|---|---:|---|---:|" + "---:|" * (len(FORMS) + 3)]
    for r in rows:
        out.append(f"| {r.regime} | {r.pair} | {r.arm} | {r.measured['attainment']:.3f} | "
                   + " | ".join(f"{r.said[f]['attainment']:.3f}" for f in FORMS)
                   + f" | {r.measured['mean_latency_s']:.2f} | {r.said['moving']['mean_latency_s']:.2f} | "
                     f"{r.said['held']['mean_latency_s']:.2f} |")
    return "\n".join([*out, ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="what", required=True)
    p = sub.add_parser("predict")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--replications", type=int, default=pq.REPLICATIONS)
    p = sub.add_parser("report")
    p.add_argument("--predictions", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.what == "report":
        text = report(read_rows(json.loads(args.predictions.read_text(encoding="utf-8"))))
        args.out.write_text(text, encoding="utf-8", newline="\n")
        print(text)
        return 0
    runs = valid_runs()
    startups = startup_times(runs)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        said = list(pool.map(predict_run, [(r, startups, args.replications) for r in runs]))
    slo = november.slo_ms(json.loads(PARAMETERS.read_text(encoding="utf-8")))
    args.out.write_text(json.dumps({"slo_ms": slo, "replications": args.replications, "seed": pq.SEED, "runs": said},
                                   indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(said)} runs, {args.replications} replications each")
    return 0


if __name__ == "__main__":
    sys.exit(main())
