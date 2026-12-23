"""WP19 step 1: write SERVING_CURVES.md from the T4 kernel's committed outputs.

    python research/gpu/serving_curves.py

Reads every data/serving_curves_t4_v*.csv (the Kaggle kernel
research/calibration/kernels/polyforge-serving-curves, one file per kernel
version), its environment_t4_v*.json and, where Kaggle returned one, its
kernel_log_t4_v*.txt, and plant 2's mode-B constants from
research/plant2/CONSTANTS.md, and writes SERVING_CURVES.md beside this file.

Two engine modes were run and are never pooled: "compiled" (vLLM's default:
torch.compile with, on this GPU, piecewise CUDA graphs) and "eager"
(enforce_eager=True: neither). Nothing is fitted and nothing is fed back into
plant 2: the curves are reported beside the CPU results (plan, WP19).
"""

from __future__ import annotations

import csv
import json
import re
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DATA = HERE / "data"
CONSTANTS = REPO / "research" / "plant2" / "CONSTANTS.md"
OUT = HERE / "SERVING_CURVES.md"
TIERS = ("small", "mid", "large")
MODES = ("compiled", "eager")
CAUSE = re.compile(r"(?:torch\.)?\w*(?:Accelerator|OutOfMemory|Runtime|Assertion)Error: [^\\\"\n]{1,160}")

Cell = tuple[str, str, int]     # tier, engine mode, requests in flight


def mode_of(row: dict) -> str:
    return "eager" if row["enforce_eager"] == "True" else "compiled"


def mode_b_constants(path: Path = CONSTANTS) -> dict[str, float]:
    """Mode-B rows of plant 2's constants table: key -> value."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) > 3 and cells[0].startswith("`") and cells[1] in ("B", "A,B"):
            try:
                out[cells[0].strip("`")] = float(cells[2])
            except ValueError:
                continue        # a constant without a numeric value is not used here
    return out


def load(data: Path = DATA) -> tuple[list[dict], list[tuple[str, dict]], dict[str, str]]:
    """(rows with their kernel version, environments, root cause of a crash per version)."""
    rows, envs, causes = [], [], {}
    for path in sorted(data.glob("serving_curves_t4_v*.csv")):
        version = path.stem.rsplit("_", 1)[-1]
        with path.open(newline="", encoding="utf-8") as f:
            rows += [{**r, "version": version} for r in csv.DictReader(f)]
        env = data / f"environment_t4_{version}.json"
        if env.exists():
            envs.append((version, json.loads(env.read_text(encoding="utf-8"))))
        log = data / f"kernel_log_t4_{version}.txt"
        if log.exists():
            found = CAUSE.search(log.read_text(encoding="utf-8", errors="replace"))
            causes[version] = found.group(0).strip() if found else "no error line found in the log"
    if not rows:
        raise SystemExit(f"no serving_curves_t4_v*.csv in {data}")
    return rows, envs, causes


def summarise(rows: list[dict]) -> tuple[dict[Cell, dict], list[dict]]:
    """Medians per (tier, mode, requests in flight), and the failure rows."""
    cells: dict[Cell, list[dict]] = {}
    for r in rows:
        if not r["error"]:
            cells.setdefault((r["tier"], mode_of(r), int(r["concurrency"])), []).append(r)
    stats = {}
    for key, rs in cells.items():
        walls = sorted(float(r["wall_s"]) for r in rs)
        stats[key] = {
            "n": len(rs), "tp": rs[0]["tensor_parallel"], "model": rs[0]["model"].split("/")[-1],
            "wall": statistics.median(walls), "min": walls[0], "max": walls[-1],
            "rps": statistics.median(float(r["rps"]) for r in rs),
            "tok": statistics.median(float(r["tokens_per_s"]) for r in rs),
        }
    return stats, [r for r in rows if r["error"]]


def curve_table(stats: dict[Cell, dict]) -> list[str]:
    lines = ["| tier | model | GPUs | engine mode | in flight | n | latency s [min, max] | requests/s | tokens/s |",
             "|---|---|---:|---|---:|---:|---|---:|---:|"]
    for tier, mode, c in sorted(stats, key=lambda k: (TIERS.index(k[0]), MODES.index(k[1]), k[2])):
        s = stats[(tier, mode, c)]
        lines.append(f"| {tier} | {s['model']} | {s['tp']} | {mode} | {c} | {s['n']} | "
                     f"{s['wall']:.3f} [{s['min']:.3f}, {s['max']:.3f}] | {s['rps']:.2f} | {s['tok']:.1f} |")
    return lines


def failure_lines(errors: list[dict], causes: dict[str, str]) -> list[str]:
    if not errors:
        return ["- none"]
    lines = []
    for r in errors:
        cause = causes.get(r["version"], "cause unknown: Kaggle returned an empty log for this version")
        lines.append(f"- {r['tier']}, {mode_of(r)}, at {r['concurrency']} in flight ({r['version']}): "
                     f"{r['error'].split(':')[0]}; {cause}")
    return lines


def comparison(stats: dict[Cell, dict], consts: dict[str, float]) -> list[str]:
    """Compiled mode (the mode every tier ran) beside plant 2's mode-B constants."""
    capacity = consts["replica_capacity_wu"]
    units = {"small": 1.0, "mid": consts["wu_tier_mid"], "large": consts["wu_tier_large"]}
    lines = ["| tier | one request: vLLM / plant 2 | saturated requests/s: vLLM / plant 2 |", "|---|---|---|"]
    for tier in TIERS:
        mine = {c: s for (t, m, c), s in stats.items() if t == tier and m == "compiled"}
        if not mine:
            lines.append(f"| {tier} | not measured | not measured |")
            continue
        base = consts[f"tier_latency_{tier}"]
        single = mine[1]["wall"] * 1000
        c, peak = max(mine.items(), key=lambda kv: kv[1]["rps"])
        saturated = ("no curve: one level measured" if len(mine) == 1
                     else f"{peak['rps']:.2f} at {c} in flight / {capacity / units[tier]:.2f}")
        lines.append(f"| {tier} | {single:.0f} ms / {base:.0f} ms ({single / base - 1:+.0%}) | {saturated} |")
    return lines


def report(stats: dict[Cell, dict], errors: list[dict], envs: list[tuple[str, dict]],
           causes: dict[str, str], consts: dict[str, float]) -> str:
    env_lines = [f"- {v}: vLLM {e['vllm']}, torch {e['torch']}, Python {e['python']}; {'; '.join(e['gpus'])}"
                 for v, e in envs]
    both = [stats.get(("small", m, 1)) for m in MODES]
    modes = (f" The small tier's one request took {both[0]['wall']:.3f} s compiled and {both[1]['wall']:.3f} s "
             "eager, so compilation and graphs do matter here." if all(both) else "")
    return "\n".join([
        "# WP19 step 1: serving curves per tier under vLLM on the free T4 pool", "",
        "Generated by `research/gpu/serving_curves.py` from `research/gpu/data/` (the Kaggle kernel "
        "`research/calibration/kernels/polyforge-serving-curves`, one CSV per kernel version). Exploratory; "
        "reported beside the CPU results and never pooled with them. Plant 2 is not refitted from these "
        "numbers: WP14's frozen design pins its constants (plan, WP19).", "",
        "Protocol: c identical requests handed to vLLM's offline engine at once, 48 new tokens each (min = max, "
        "greedy, fp16), prefix caching off, 3 warm-ups at one request, then 5 repetitions per level. All "
        "requests of a batch start together and decode the same 48 steps, so the batch's wall time is each "
        "request's latency; throughput is c over that time. Medians are over repetitions: the slowest ones were "
        "mostly the first or second at a new level.", "",
        "## Environment", "", *env_lines, "", "## Curves", "", *curve_table(stats), "",
        "## Failures", "", *failure_lines(errors, causes), "",
        "The small tier therefore has no curve: its engine died at two requests in flight in both modes. It had "
        "died in the September probe too, and was not tried a fourth time.", "",
        "## Beside plant 2's mode B", "", *comparison(stats, consts), "",
        "Compiled mode only. Plant 2's latencies are single-stream transformers measurements on the same T4s; its "
        f"saturated rate is `replica_capacity_wu` ({consts['replica_capacity_wu']} wu/s, transformers at batch 64) "
        f"over the tier's work units (mid {consts['wu_tier_mid']}, derived; large {consts['wu_tier_large']}, "
        "swept, with no batched measurement behind it) (`research/plant2/CONSTANTS.md`).", "",
        "## Reading", "",
        "On this GPU (sm_75) vLLM 0.11.0 falls back from FlashAttention 2 to FlexAttention and from full to "
        f"piecewise CUDA graphs.{modes} It answers one request sooner than transformers and saturates at a lower "
        "rate, as the September probe found (`research/calibration/TIER_BENCH.md`, with its correction of "
        "2026-12-23). The curves describe that fallback path. They say nothing about a GPU where the full one runs.",
    ]) + "\n"


def main() -> int:
    rows, envs, causes = load()
    stats, errors = summarise(rows)
    OUT.write_text(report(stats, errors, envs, causes, mode_b_constants()), encoding="utf-8", newline="\n")
    print(f"wrote {OUT} ({len(stats)} cells, {len(errors)} failures)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
