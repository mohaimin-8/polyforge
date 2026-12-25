"""Section 16 of EXPLORATORY_RERUNS.md: two facts about the demand the campaigns ran on.

What the batch jobs of the CRUD classes weigh, and how the eight tenants of the
BurstGPT windows were made. Computed from the workload definitions and the
committed windows (eval/harness/trace_cache/); nothing runs. It is a section,
not a record: analysis_exploratory_reruns.py writes the file.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import exploratory_reruns  # noqa: E402,F401  (puts the harness on the path)
import model  # noqa: E402
from harness import trace_workloads, workloads  # noqa: E402

MAIN_MATRIX = ("crud_bursty", "crud_steady", "ai_cacheable", "ai_uncacheable", "agentic")
BATCH = "batch"


@dataclass(frozen=True)
class Window:
    rates: np.ndarray    # ten-minute intervals x tenants, requests per second after scaling
    scale: float         # what the trace's counts were multiplied by


def batch_classes() -> list[str]:
    return sorted(name for name in MAIN_MATRIX if BATCH in workloads.WORKLOAD_CLASSES[name].base_rps)


def batch_share(workload: str) -> tuple[float, float]:
    """Batch jobs' share of a class's requests and of the replica work they ask for."""
    rates = workloads.WORKLOAD_CLASSES[workload].base_rps
    work = {kind: rate * model.WORK_UNITS[kind] for kind, rate in rates.items()}
    return rates[BATCH] / sum(rates.values()), work[BATCH] / sum(work.values())


@cache
def trace_windows() -> tuple[Window, ...]:
    """The 96 windows at the ten-minute resolution of their counts."""
    out = []
    for name in trace_workloads.names():
        meta = trace_workloads.meta(name)
        tenants, buckets = trace_workloads.window(name, meta["buckets"] - 1)
        every = meta["rate_bucket_s"] // model.CONTROL_INTERVAL_S
        out.append(Window(np.array([[b[t].rps["chat"] for t in tenants] for b in buckets[::every]]),
                          meta["scale_factor"]))
    return tuple(out)


def mean_pair_correlation(rates: np.ndarray) -> float | None:
    """Mean Pearson correlation over all pairs of columns; None if a column never moves."""
    if (rates.std(axis=0) == 0).any():
        return None
    matrix = np.corrcoef(rates.T)
    return float(matrix[np.triu_indices(len(matrix), 1)].mean())


def section() -> list[str]:
    windows = trace_windows()
    found = [c for c in (mean_pair_correlation(w.rates) for w in windows) if c is not None]
    low, middle, high = np.percentile(found, [25, 50, 75])
    counts = [float((w.rates * 600 / w.scale).mean()) for w in windows]
    shares = {name: batch_share(name) for name in batch_classes()}
    return ["## 16. What the demand is made of", "",
            f"**Batch jobs.** Two classes of the main matrix contain them. A batch job is "
            f"{model.WORK_UNITS[BATCH]:g} work units and counts as CRUD traffic, with the CRUD latency target.", "",
            "| class | share of requests | share of replica work |", "|---|---:|---:|",
            *[f"| `{name}` | {requests:.1%} | {work:.1%} |" for name, (requests, work) in shares.items()], "",
            "**The tenants of the BurstGPT windows.** The trace names no tenants. `research/traces/etl_burstgpt.py` "
            "deals each request to one of eight at random. The windows hold their counts per ten minutes, as a "
            f"constant rate, multiplied by {windows[0].scale:.1f} to bring the mean load to one replica's capacity "
            f"per tenant. In the median window a tenant has {np.median(counts):.1f} requests of the trace per ten "
            "minutes. The eight rates therefore rise and fall together: their mean pairwise correlation is "
            f"{middle:.2f} in the median window (quartiles {low:.2f} and {high:.2f}; {len(found)} of {len(windows)} "
            "windows, the others have a tenant whose rate never changes).", ""]
