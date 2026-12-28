"""WP17 main runs: is the host as fast as when the service was calibrated? (programme 2)

The planners plan with research/hvpa/calibration.json, measured on this host on
2026-11-16. On 2026-12-25 it was not: the processor stayed at its base clock (the
laptop's own adapter had broken and it ran on a 33 W phone charger) and one core
served 10.3 requests a second instead of 18.1. smoke_live.py's A4 run met 8 % of its
deadlines, 65 % in November, and all its checks passed. A run on such a host measures
another system, so main_guard.py asks for two things:

  before H8       this script: one pod of 1 core under the calibration's own closed
                  loop (cpu_curve.py --phases capacity, 90 s). Within TOLERANCE of
                  the calibrated rate, the host's own speed (SHA-256 on one thread)
                  is kept as the reference; otherwise nothing is, and no run starts;
  before a run    slower(): the host's own speed, two seconds, against that reference.

    python host_speed.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Callable

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import calibrate_service as cs  # noqa: E402
import live  # noqa: E402

CALIBRATION = HERE.parents[1] / "research" / "hvpa" / "calibration.json"
REFERENCE = HERE.parent / "out" / "hvpa" / "host_speed.json"
JOB = "wp17-speed"
CORES = 1.0
TOLERANCE = 0.10        # of the service's rate: the calibration repeated itself within 1 %
HOST_TOLERANCE = 0.15   # of the host's own speed: its clock moves with its temperature
BURST_S = 0.1
BUFFER = b"\0" * (1 << 20)


def calibrated_rps(calibration: dict) -> float:
    return {cpu: rps for cpu, rps in calibration["capacity_curve"]}[CORES]


def probe_job() -> dict:
    """The calibration's Job for one pod, its closed-loop rate alone."""
    job = cs.job(CORES, level_seconds=60.0)
    job["metadata"]["name"] = JOB
    job["spec"]["template"]["spec"]["containers"][0]["command"] += ["--phases", "capacity"]
    return job


def service_rps() -> float:
    """Requests a second of one pod of 1 core under a closed loop, no arm running."""
    live.reset()
    cs.set_level(CORES)
    measure = cs.kubectl("create", "configmap", "wp17-measure", "--dry-run=client", "-o", "yaml",
                         f"--from-file={cs.TESTBED / 'measure' / 'load_curve.py'}",
                         f"--from-file={HERE / 'measure' / 'cpu_curve.py'}")
    cs.kubectl("apply", "-f", "-", stdin=measure)
    cs.kubectl("delete", "job", JOB, "--ignore-not-found", "--wait=true")
    cs.kubectl("apply", "-f", "-", stdin=yaml.safe_dump(probe_job()))
    cs.wait_job(JOB, timeout_s=600.0)
    meta, _ = cs.cpu_curve.parse(cs.kubectl("logs", f"job/{JOB}"))
    return float(meta["mu_pre_rps"])


def one_burst() -> float:
    """MB of SHA-256 a second over BURST_S: the service's own work, on the host."""
    done, start = 0, time.perf_counter()
    while (spent := time.perf_counter() - start) < BURST_S:
        hashlib.sha256(BUFFER).digest()
        done += 1
    return done / spent


def hash_rate(bursts: int = 20, burst: Callable[[], float] = one_burst) -> float:
    """The best of some short bursts: other programs can only slow one down."""
    return max(burst() for _ in range(bursts))


def slower(rate: Callable[[], float] = hash_rate) -> str:
    """Why the host is too slow for a run ('' when it is not)."""
    share = rate() / json.loads(REFERENCE.read_text(encoding="utf-8"))["hash_mb_s"]
    return "" if share >= 1 - HOST_TOLERANCE else f"the host runs at {share * 100:.0f} % of its reference speed"


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args(argv)
    REFERENCE.unlink(missing_ok=True)   # one from before a slowdown must not stand
    want, got = calibrated_rps(json.loads(CALIBRATION.read_text(encoding="utf-8"))), service_rps()
    print(f"one core serves {got:.1f} requests a second, {got / want * 100:.0f} % of the calibration's {want:.1f}")
    if abs(got / want - 1) > TOLERANCE:
        print("this host does not run at the calibrated speed: no reference kept, the main runs do not start")
        return 1
    reference = {"measured": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "service_rps": got, "calibrated_rps": want,
                 "hash_mb_s": hash_rate()}
    REFERENCE.parent.mkdir(parents=True, exist_ok=True)
    REFERENCE.write_text(json.dumps(reference, indent=1), encoding="utf-8")
    print(f"reference kept: {reference['hash_mb_s']:.0f} MB/s of SHA-256 on one thread ({REFERENCE})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
