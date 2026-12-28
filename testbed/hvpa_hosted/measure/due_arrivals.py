"""The calibration's open loop with every arrival's thread started when the arrival is due (programme 2, H11).

load_curve.py, which H8 froze, gives each arrival of a level its thread at the level's start. At two cores a hosted
machine serves 49 requests/s, so a minute at 90 % of that starts 2,650 threads, more than the Job's 256 MiB hold
("can't start new thread": 27 December, the third and the fourth calibration). Here the pool takes an arrival LEAD_S
before its time. The arrivals, the requests and the records stay load_curve's, and still none waits for a free worker.

The calibration's Job runs this file with cpu_curve.py and load_curve.py beside it.
"""

from __future__ import annotations

import sys
import time
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Callable

import load_curve

LEAD_S = 0.05


class DuePool(ThreadPoolExecutor):
    """load_curve's pool. An arrival comes as (its number, its time on perf_counter's clock); a closed loop's worker
    comes with its number alone and starts at once."""

    def submit(self, fn: Callable, /, *args: float) -> Future:
        if len(args) == 2:
            time.sleep(max(0.0, args[1] - LEAD_S - time.perf_counter()))
        return super().submit(fn, *args)


def main(argv: list[str] | None = None) -> int:
    import cpu_curve

    load_curve.ThreadPoolExecutor = DuePool
    return cpu_curve.main(argv)


if __name__ == "__main__":
    sys.exit(main())
