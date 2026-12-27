"""The laptop's processor at one steady clock and with nothing else to do, and the record that it was (WP11c).

Left alone, the clock follows heat and the firmware's power limit: during a
calibration in the night of 27 December 2026 the same single requests became
27 % slower within an hour. A calibration then describes a machine that the
cells no longer run on. So the clock is held at HELD_MHZ for the calibration
and for every cell, and it is sampled all the time. With every model server
busy the package then takes 8.9 W; when hot, the firmware lets it have about
10 W, so the limit alone decides the clock.

The next calibration held the clock, but the laptop was used beside it: two of
its loops, repeated when it was not, ran 12 % and 25 % faster. So what Windows
itself takes from the processor is sampled too, in two numbers. The testbed runs
in a virtual machine, which both leave out. The first is all of Windows' time;
half of it and more is the cost of running that machine, and follows its load.
The second is the time in which Windows' programs compute (user mode): it says
whether somebody, or something, uses the laptop.

  held     sets Windows' "maximum processor frequency" of the active power
           plan for the length of a block, and lifts it afterwards. A power cut
           leaves the limit in place: `python host_clock.py release` lifts it.
  Watch    samples clock, package power, temperature and what Windows itself keeps
           busy every SAMPLE_S seconds with its own typeperf, into a CSV file.
  problem  the rules of validity: of a run's samples, at least STEADY_SHARE must
           lie within TOLERANCE of the limit; on the run's average Windows'
           programs may keep at most QUIET_CORES of the hardware threads busy,
           and Windows with them, and with running the machine, HOST_CORES.

    python host_clock.py show | release
"""

from __future__ import annotations

import contextlib
import csv
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean
from typing import Callable, Iterator, Mapping, Sequence

HELD_MHZ = 1200
NO_LIMIT = 0
SAMPLE_S = 5
TOLERANCE = 0.05
STEADY_SHARE = 0.95
QUIET_CORES = 0.6        # 27 December 2026: 0.3 to 0.4 beside a busy model and nobody at the laptop, 0.8 with light work
HOST_CORES = 1.7         # 1.28 to 1.65 in the calibration's loops; at 1.88 pods ran 5% below their law (rehearsal_v3/)
SETTING = ("SCHEME_CURRENT", "SUB_PROCESSOR", "PROCFREQMAX")
COUNTERS = (r"\Processor Information(_Total)\% Processor Performance", r"\Energy Meter(rapl_package0_pkg)\Power",
            r"\Thermal Zone Information(*)\Temperature",
            r"\Hyper-V Hypervisor Root Virtual Processor(_Total)\% Total Run Time", r"\Processor(_Total)\% User Time")
FIELDS = ("unix", "mhz", "watt", "celsius", "host_cores", "user_cores")
KELVIN = 273.15


@dataclass(frozen=True)
class Sample:
    unix: float
    mhz: float
    watt: float
    celsius: float
    host_cores: float            # hardware threads that Windows itself keeps busy, outside the testbed's machine
    user_cores: float            # of these, the ones in which its programs compute


def powercfg(*args: str) -> str:
    done = subprocess.run(["powercfg", *args], capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"powercfg {' '.join(args)}: {(done.stderr or done.stdout).strip()}")
    return done.stdout


def limits(run: Callable[..., str] = powercfg) -> tuple[int, int]:
    """The maximum processor frequency in MHz on the mains and on battery (0: no limit)."""
    values = re.findall(r"Setting Index:\s*(0x[0-9a-fA-F]+)", run("/qh", *SETTING))
    if len(values) != 2:
        raise RuntimeError("Windows did not say what the maximum processor frequency is")
    return int(values[0], 16), int(values[1], 16)


def set_limit(mhz: int, run: Callable[..., str] = powercfg) -> None:
    for which in ("/setacvalueindex", "/setdcvalueindex"):
        run(which, *SETTING, str(mhz))
    run("/setactive", SETTING[0])
    if limits(run) != (mhz, mhz):
        raise RuntimeError(f"the clock limit of {mhz} MHz was not taken over")


@contextlib.contextmanager
def held(mhz: int, run: Callable[..., str] = powercfg) -> Iterator[None]:
    """The clock limited to `mhz` inside the block, no limit after it."""
    set_limit(mhz, run)
    try:
        yield
    finally:
        set_limit(NO_LIMIT, run)


def nominal_mhz() -> float:
    """The clock that the counter calls 100 %."""
    out = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).MaxClockSpeed"],
                         capture_output=True, text=True, check=True)
    return float(out.stdout)


def parse(line: str, nominal: float, now: float, threads: int = os.cpu_count() or 1) -> Sample | None:
    """One line of typeperf's CSV; None for its headings and messages."""
    try:
        cells = next(csv.reader([line]))
        performance, milliwatt, kelvin, host, user = (float(x) for x in cells[1:6])
    except (StopIteration, ValueError):
        return None
    return Sample(round(now, 1), round(nominal * performance / 100), round(milliwatt / 1000, 2),
                  round(kelvin - KELVIN, 1), round(threads * host / 100, 3), round(threads * user / 100, 3))


class Watch:
    """Samples in the background while the block runs, appended to `path`."""

    def __init__(self, path: Path, command: Sequence[str] | None = None, nominal: float | None = None) -> None:
        self.path, self.samples = path, []
        self.command = list(command or ("typeperf", *COUNTERS, "-si", str(SAMPLE_S)))
        self.nominal = nominal or nominal_mhz()

    def __enter__(self) -> "Watch":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.process = subprocess.Popen(self.command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.process.kill()
        self.process.wait()
        self.thread.join()

    def _read(self) -> None:
        new = not self.path.exists()
        with self.path.open("a", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            if new:
                w.writerow(FIELDS)
            for line in self.process.stdout:
                if (s := parse(line, self.nominal, time.time())) is not None:
                    self.samples.append(s)
                    w.writerow([getattr(s, name) for name in FIELDS])
                    f.flush()

    def between(self, start: float, end: float) -> list[Sample]:
        return [s for s in list(self.samples) if start <= s.unix <= end]


def summary(samples: Sequence[Sample], held_mhz: int) -> dict:
    """What a run's record says about the processor."""
    if not samples:
        return {"held_mhz": held_mhz, "samples": 0}
    near = [abs(s.mhz - held_mhz) <= TOLERANCE * held_mhz for s in samples]
    clock = [s.mhz for s in samples]
    return {"held_mhz": held_mhz, "samples": len(samples), "mean_mhz": round(fmean(clock), 1), "min_mhz": min(clock),
            "max_mhz": max(clock), "steady_share": round(fmean(near), 4),
            "mean_watt": round(fmean(s.watt for s in samples), 2), "max_celsius": max(s.celsius for s in samples),
            "host_cores": round(fmean(s.host_cores for s in samples), 3),
            "user_cores": round(fmean(s.user_cores for s in samples), 3)}


def problem(record: Mapping | None) -> str | None:
    """Why the processor's record rules a run out, if it does."""
    if record is None:
        return None
    if not record["samples"]:
        return "the processor's clock was not recorded"
    if record["steady_share"] < STEADY_SHARE:
        return (f"the clock left {record['held_mhz']} MHz: {record['steady_share']:.0%} of the samples near it, "
                f"lowest {record['min_mhz']:.0f} MHz")
    if record["user_cores"] > QUIET_CORES:
        return f"the laptop was not quiet: Windows' programs kept {record['user_cores']:.2f} threads busy"
    if record["host_cores"] > HOST_CORES:
        return f"the laptop was not quiet: Windows and its programs kept {record['host_cores']:.2f} threads busy"
    return None


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args not in (["show"], ["release"]) or os.name != "nt":
        raise SystemExit("usage, on Windows: host_clock.py show | release")
    if args == ["release"]:
        set_limit(NO_LIMIT)
    mains, battery = limits()
    print(f"maximum processor frequency: {mains or 'no limit'} on the mains, {battery or 'no limit'} on battery")
    return 0


if __name__ == "__main__":
    sys.exit(main())
