"""The queue model's parameters from the short calibration (programme 2, WP11c).

Everything is read from calibrate_queue.py's rows; no cell takes part.

  alone   a request's lone time is a line in its prompt tokens and its answer
          tokens, fitted by least squares to the requests that ran one at a
          time. Every calibration request gets its lone time from that line,
          so L0 and the sizes rest on all of them.
  speed   what a pod gets done in a loop's window: the lone seconds of the
          requests it served there (one served partly inside the window counts
          in proportion), per second and pod. A request's service is the last
          prompt_ms + predicted_ms before its answer, the server's own times.
  laws    log speed = theta x log(requests in service)
                      + gamma x cores kept busy by other pods,
          one theta per tier and one gamma, least squares over all loops with
          equal weights and no intercept: one request alone has speed 1.
          (the step form; batch_fit.py takes the same loops apart into the
          parts of a batch's time, for the primary form)

The rate at which a pool of n pods gets through the calibration's requests with
every slot taken is written as WP11's curves are (small_r1/ and so on), where
cell_schedules.py looks for the capacity that scales a cell's demand.

    python queue_fit.py --calibration calibration_v3 [--again calibration_v3_again]
        # parameters.json, CALIBRATION.md, <tier>_r<n>/
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Mapping, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import batch_fit  # noqa: E402
import batch_sim  # noqa: E402
import queue_sim as qs  # noqa: E402

TIERS = ("small", "mid")
SHORTEST_S = 1e-3        # a lone time below this is a line extended too far


@dataclass(frozen=True)
class Served:
    """One answered request of a calibration loop."""
    point: str
    tier: str
    start_s: float
    end_s: float
    prompt: float
    answer: float
    service_s: float


@dataclass(frozen=True)
class Speed:
    """One tier in one loop: what the laws are fitted to."""
    point: str
    tier: str
    in_service: int          # requests in service in each of its pods
    others: int              # cores that other pods keep busy
    speed: float             # lone seconds got through per second and pod
    requests: int


def read_calibration(folder: Path) -> tuple[list[Served], dict]:
    with gzip.open(folder / "requests.csv.gz", "rt", encoding="utf-8") as f:
        rows = [Served(r["point"], r["tier"], float(r["start_s"]), float(r["end_s"]), float(r["prompt_n"]),
                       float(r["predicted_n"]), (float(r["prompt_ms"]) + float(r["predicted_ms"])) / 1000)
                for r in csv.DictReader(f) if not r["error"]]
    return rows, json.loads((folder / "meta.json").read_text(encoding="utf-8"))


def with_repeats(folder: Path, again: Path | None) -> tuple[list[Served], dict]:
    """The calibration, every loop that was measured again (its warm-up aside) taken from the second folder."""
    rows, meta = read_calibration(folder)
    if again is None:
        return rows, meta
    new_rows, new_meta = read_calibration(again)
    repeated = {p["name"]: p for p in new_meta["points"] if p["kind"] != "warm"}
    both = [r for r in rows if r.point not in repeated] + [r for r in new_rows if r.point in repeated]
    return both, {**meta, "points": [repeated.get(p["name"], p) for p in meta["points"]],
                  "repeated": {"folder": again.name, "points": list(repeated)}}


def lone_line(rows: Sequence[Served]) -> tuple[np.ndarray, float]:
    """(intercept, seconds per prompt token, seconds per answer token) and R squared."""
    x = np.array([[1.0, r.prompt, r.answer] for r in rows])
    y = np.array([r.end_s - r.start_s for r in rows])
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    left = y - x @ beta
    return beta, 1.0 - float(left @ left) / float(((y - y.mean()) ** 2).sum())


def lone_seconds(r: Served, line: Sequence[float]) -> float:
    return max(SHORTEST_S, float(line[0] + line[1] * r.prompt + line[2] * r.answer))


def inside(r: Served, window: Sequence[float]) -> float:
    """The share of a request's service that lies in the window."""
    return max(0.0, min(r.end_s, window[1]) - max(r.end_s - r.service_s, window[0])) / r.service_s


def speed(rows: Sequence[Served], line: Sequence[float], window: Sequence[float], pods: int) -> float:
    return sum(lone_seconds(r, line) * inside(r, window) for r in rows) / (window[1] - window[0]) / pods


def other_busy_cores(point: Mapping, tier: str) -> int:
    """Cores kept busy, beside one pod of `tier`, by the pods that the point's loops load."""
    pods = dict(zip(TIERS, point["pools"]))
    return sum(qs.CORES[t] * pods[t] for t in point["workers"]) - qs.CORES[tier]


def busy_loops(rows: Sequence[Served], meta: Mapping) -> Iterator[tuple[Mapping, str, int, int, list[Served]]]:
    """(loop, tier, pods, requests in service in each, its requests) of every loop with several at a time."""
    for point in (p for p in meta["points"] if p["kind"] in ("slots", "full", "together")):
        for tier, workers in point["workers"].items():
            pods = point["pools"][TIERS.index(tier)]
            own = [r for r in rows if r.point == point["name"] and r.tier == tier]
            yield point, tier, pods, min(qs.SLOTS, workers // pods), own


def speeds(rows: Sequence[Served], meta: Mapping, lines: Mapping[str, Sequence[float]]) -> list[Speed]:
    return [Speed(point["name"], tier, k, other_busy_cores(point, tier),
                  speed(own, lines[tier], point["window_s"], pods), len(own))
            for point, tier, pods, k, own in busy_loops(rows, meta)]


def batch_loops(rows: Sequence[Served], meta: Mapping, lines: Mapping[str, Sequence[float]]) -> list[batch_fit.Loop]:
    """The same loops for the batch law: their prompts' and their answers' lone seconds per second and pod."""
    out = []
    for point, tier, pods, k, own in busy_loops(rows, meta):
        fixed, per_prompt, per_answer = lines[tier]
        lo, hi = point["window_s"]
        prompts = sum(inside(r, (lo, hi)) * (fixed + per_prompt * r.prompt) for r in own) / (hi - lo) / pods
        answers = sum(inside(r, (lo, hi)) * per_answer * r.answer for r in own) / (hi - lo) / pods
        out.append(batch_fit.Loop(point["name"], tier, k, other_busy_cores(point, tier), prompts, answers))
    return out


def laws(measured: Sequence[Speed]) -> tuple[dict[str, float], dict[str, float], np.ndarray]:
    """theta per tier and gamma, their standard errors, and the residuals of log speed."""
    names = [*(f"theta_{t}" for t in TIERS), "gamma"]
    x = np.array([[math.log(m.in_service) if m.tier == t else 0.0 for t in TIERS] + [float(m.others)]
                  for m in measured])
    y = np.log([m.speed for m in measured])
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    left = y - x @ beta
    freedom = len(y) - x.shape[1]
    cov = np.linalg.inv(x.T @ x) * float(left @ left) / freedom
    return dict(zip(names, beta.tolist())), dict(zip(names, np.sqrt(np.diag(cov)).tolist())), left


def lone_loops(rows: Sequence[Served], meta: Mapping, lines: Mapping[str, Sequence[float]]) -> list[dict]:
    """The loops with one request at a time: lone seconds got through per second, on their tier's line."""
    out = []
    for point in (p for p in meta["points"] if p["kind"] == "alone"):
        for tier in point["workers"]:
            own = [r for r in rows if r.point == point["name"] and r.tier == tier]
            done = sum(lone_seconds(r, lines[tier]) for r in own)
            out.append({"point": point["name"], "tier": tier, "requests": len(own),
                        "speed": done / sum(r.end_s - r.start_s for r in own)})
    return out


def fit(rows: Sequence[Served], meta: Mapping) -> dict:
    alone = {p["name"] for p in meta["points"] if p["kind"] == "alone"}
    used = {p["name"] for p in meta["points"] if p["kind"] != "warm"}
    lines, tiers = {}, {}
    for tier in TIERS:
        own = [r for r in rows if r.tier == tier and r.point in used]
        ran_alone = [r for r in own if r.point in alone]
        line, r2 = lone_line(ran_alone)
        seconds = [lone_seconds(r, line) for r in own]
        l0 = float(np.mean(seconds))
        lines[tier] = line
        tiers[tier] = {"l0_s": l0, "cores": qs.CORES[tier], "sizes": [round(s / l0, 6) for s in seconds],
                       "line": {"intercept_s": float(line[0]), "per_prompt_token_s": float(line[1]),
                                "per_answer_token_s": float(line[2]), "r2": r2, "requests": len(ran_alone)},
                       "alone_mean_s": float(np.mean([r.end_s - r.start_s for r in ran_alone]))}
        tiers[tier]["answers"] = [round(r.answer) for r in own]
    measured = speeds(rows, meta, lines)
    values, errors, left = laws(measured)
    batches = batch_fit.fit(batch_loops(rows, meta, lines))
    for tier in TIERS:
        tiers[tier]["theta"] = values[f"theta_{tier}"]
        tiers[tier]["batch"] = batch_fit.costs(lines[tier], batches["steps"][tier], qs.CORES[tier])
    return batch_fit.rounded(
        {"tiers": tiers, "gamma": values["gamma"], "standard_errors": errors, "batches": batches,
         "residual_sd": float(np.std(left, ddof=3)), "alone": lone_loops(rows, meta, lines),
         "loops": [{**m.__dict__, "fitted": m.speed / math.exp(e)} for m, e in zip(measured, left)]})


def plant(parameters: Mapping) -> qs.Plant:
    return qs.Plant({t: qs.Tier(p["l0_s"], p["theta"], p["cores"], tuple(p["sizes"]))
                     for t, p in parameters["tiers"].items()}, parameters["gamma"])


def host(parameters: Mapping) -> batch_sim.Host:
    """The same calibration as the primary form takes it."""
    tiers = {t: batch_sim.Costs(**{**p["batch"], "steps_s": tuple(p["batch"]["steps_s"])})
             for t, p in parameters["tiers"].items()}
    return batch_sim.Host(tiers, parameters["batches"]["gamma"])


def load_plant(path: Path) -> qs.Plant:
    return plant(json.loads(path.read_text(encoding="utf-8")))


def capacities(p: Mapping) -> dict[tuple[str, int], float]:
    """Requests per second of every pool that was measured full with its tier alone."""
    out = {}
    for m in p["loops"]:
        tier, _, pods = m["point"].partition("_r")
        if tier in TIERS and pods.isdigit():
            out[tier, int(pods)] = m["speed"] * int(pods) / p["tiers"][tier]["l0_s"]
    return out


def write_capacities(p: Mapping, folder: Path) -> None:
    for (tier, pods), rate in capacities(p).items():
        target = folder / f"{tier}_r{pods}"
        target.mkdir(exist_ok=True)
        meta = {"tier": tier, "replicas": pods, "mu_trace_rps": rate, "source": f"queue_fit.py, loop {target.name}"}
        text = json.dumps(meta, indent=1) + "\n"
        (target / "load_curve_meta.json").write_text(text, encoding="utf-8", newline="\n")


def repeats(meta: Mapping) -> list[str]:
    again = meta.get("repeated")
    return ["", f"Measured again, in `{again['folder']}`: {', '.join(again['points'])}."] if again else []


def sittings(meta: Mapping) -> list[str]:
    parts = [f"`{s['folder']}` ({s['started']} to {s['finished']}, {len(s['loops'])} loops)"
             for s in meta.get("sittings", ())]
    return ["", f"Measured in {len(parts)} sittings: {', '.join(parts)}."] if parts else []


def batch_lines(p: Mapping) -> list[str]:
    """The batch law's costs, and the same loops beside it."""
    b, numbers = p["batches"], range(1, qs.SLOTS + 1)
    e = b["standard_errors"]
    out = ["The same loops, batch by batch (`batch_fit.py`): milliseconds of a batch by the number of answers under "
           "way in it, and what each new prompt adds, with the host to itself.", "",
           f"| tier | {' | '.join(f'{k} under way (se)' for k in numbers)} | per prompt token | per prompt |",
           "|---|" + "---:|" * (qs.SLOTS + 2)]
    for t, x in p["tiers"].items():
        c, lone = x["batch"], 1000 * x["batch"]["steps_s"][0]
        steps = [f"{1000 * s:.1f}" + (f" ({lone * e['steps'][t][str(k)]:.1f})" if str(k) in e["steps"][t] else "")
                 for k, s in zip(numbers, c["steps_s"])]
        out.append(f"| {t} | {' | '.join(steps)} | {1000 * c['per_prompt_s']:.1f} | {1000 * c['prompt_fixed_s']:.1f} |")
    ratios = ", ".join(f"{x['point']} {x['tier']} {x['speed'] / x['fitted']:.3f}" for x in b["loops"])
    return [*out, "", f"Its gamma is {b['gamma']:+.3f} (se {e['gamma']:.3f}); the residuals of log speed have a "
            f"standard deviation of {b['residual_sd']:.3f}. Speed over fitted speed: {ratios}."]


def report(p: Mapping, meta: Mapping) -> str:
    e = p["standard_errors"]
    out = ["# WP11c: the short calibration", "",
           "Generated by `testbed/validation/queue_fit.py` from the loops of `calibrate_queue.py` "
           f"({meta['started']} to {meta['finished']}). No cell takes part.", *repeats(meta), *sittings(meta), "",
           "| tier | L0 s | ran alone, mean s | s per prompt token | s per answer token | R2 of the line | requests | "
           "theta (se) |", "|---|---:|---:|---:|---:|---:|---:|---|"]
    for t, x in p["tiers"].items():
        a = x["line"]
        out.append(f"| {t} | {x['l0_s']:.3f} | {x['alone_mean_s']:.3f} | {a['per_prompt_token_s']:.4f} | "
                   f"{a['per_answer_token_s']:.4f} | {a['r2']:.3f} | {len(x['sizes'])} | {x['theta']:.3f} "
                   f"({e['theta_' + t]:.3f}) |")
    out += ["", "One request at a time, loop by loop (1: as fast as the tier's line): "
            + ", ".join(f"{m['point']} {m['speed']:.3f}" for m in p["alone"]) + ".",
            "", f"A pod's log speed changes by {p['gamma']:+.3f} (se {e['gamma']:.3f}) with every core that other "
            f"pods keep busy: {math.exp(p['gamma']) - 1:+.1%}. The residuals of log speed have a standard deviation of "
            f"{p['residual_sd']:.3f}.", "",
            "| loop | tier | in service per pod | other busy cores | requests | speed | fitted | ratio |",
            "|---|---|---:|---:|---:|---:|---:|---:|"]
    out += [f"| {m['point']} | {m['tier']} | {m['in_service']} | {m['others']} | {m['requests']} | {m['speed']:.3f} | "
            f"{m['fitted']:.3f} | {m['speed'] / m['fitted']:.3f} |" for m in p["loops"]]
    out += ["", *batch_lines(p)]
    pools = [f"{tier} x{pods} {rate:.3f}" for (tier, pods), rate in capacities(p).items()]
    out += ["", f"Requests per second with every slot taken: {', '.join(pools)}."]
    if clocks := [x["clock"] for x in meta["points"] if x.get("clock")]:
        mhz = [c["mean_mhz"] for c in clocks]
        out += ["", f"The processor's clock was held at {clocks[0]['held_mhz']} MHz. Its mean over a loop lay between "
                f"{min(mhz):.0f} and {max(mhz):.0f} MHz, the package's power at most at "
                f"{max(c['mean_watt'] for c in clocks):.1f} W."]
    return "\n".join([*out, ""])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--calibration", type=Path, required=True)
    ap.add_argument("--again", type=Path, default=None, help="loops measured again: they replace the calibration's")
    args = ap.parse_args(argv)
    rows, meta = with_repeats(args.calibration, args.again)
    p = fit(rows, meta)
    (args.calibration / "parameters.json").write_text(json.dumps(p, indent=1) + "\n", encoding="utf-8", newline="\n")
    write_capacities(p, args.calibration)
    text = report(p, meta)
    (args.calibration / "CALIBRATION.md").write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
