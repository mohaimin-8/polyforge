"""WP17 main runs: the frozen driver, started only on a cluster that is ready (programme 2).

main_runs.py, pilot.py and live.py are frozen with the protocol (C8). Two things
they do not check could cost data over 486 one-hour runs (neither happened in the
pilot: 54 runs back to back, none invalid):

  old load   when one poll of the cluster fails, live.run raises and leaves its
             k6 Job running, for up to an hour. The next attempt, or the first
             run after the driver is restarted, would be loaded twice and still
             pass pilot.problems;
  outage     with Docker or the cluster down an attempt fails in seconds, so the
             three attempts of every remaining run would be used up in minutes.
A third, a host that has become slower than the calibrated one, is host_speed.py's.

This wrapper edits no frozen file and changes nothing inside a run. Before every
attempt it waits until the cluster answers, its components are up, the LLM
testbed is scaled to zero and the host is on mains (starting Docker and the node
when they are down); deletes every load Job still running, with its pod; waits
while the host is slower than its reference; then calls the frozen live.run. Over
restarts it keeps every invalid attempt's file and the protocol's limit of three
attempts per run. One guard runs at a time.

    python main_guard.py --plan main_plan.json --out ../out/hvpa/main

resume_main.cmd starts it outside the session, the host kept awake: also after a
reboot, where the driver goes on from its records. pause_main.cmd holds it after
the present run, and at the next click lets it go on.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Iterator

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import host_speed  # noqa: E402
import live  # noqa: E402
import main_runs  # noqa: E402
import pilot  # noqa: E402

NODE = "polyforge-testbed-control-plane"
DOCKER_DESKTOP = Path(r"C:\Program Files\Docker\Docker\Docker Desktop.exe")
LLM_TESTBED = "pf-testbed"
RESET_BY_A_RUN = {("pf-hvpa", "cpuburn"), ("pf-hvpa", "planner")}   # live.reset brings these up itself
DOWN = "the cluster does not answer"
PAUSE = HERE.parent / "out" / "hvpa" / "PAUSE"   # pause_main.cmd makes and removes it
LIMIT = pilot.ATTEMPTS   # the protocol's section 9
CHECK_S = 15.0
SETTLE_S = 300.0         # healthy for this long after a start or any trouble: a host that just booted is busy
REVIVE_S = 180.0         # between two tries to start Docker and the node
SLOW_S = 60.0            # between two looks at a host that is too slow


def say(text: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} guard: {text}", flush=True)


def reasons(deployments: list[dict], ac: bool | None) -> list[str]:
    """Why no run should start now (empty: it may)."""
    out = ["the host is on battery"] if ac is False else []
    for d in deployments:
        namespace, name = d["metadata"]["namespace"], d["metadata"]["name"]
        want, have = d["spec"].get("replicas", 1), d.get("status", {}).get("availableReplicas", 0)
        if namespace == LLM_TESTBED:
            if want:
                out.append(f"{namespace}/{name} is not scaled to zero")
        elif (namespace, name) not in RESET_BY_A_RUN and have < want:
            out.append(f"{namespace}/{name} has {have} of {want} pods available")
    return out


def check() -> list[str]:
    """reasons() on the cluster and the host as they are, or that the runs are paused."""
    if PAUSE.exists():
        return [f"paused ({PAUSE.name} exists)"]
    try:
        found = json.loads(live.kubectl("get", "deployments", "-A", "-o", "json", timeout=60))["items"]
    except Exception:  # whatever kubectl's trouble is, the cluster is not usable: wait_ready goes on asking
        return [DOWN]
    return reasons(found, live.on_ac_power())


def works(cmd: list[str], run: Callable) -> bool:
    """Whether `cmd` ends well within a minute (a Docker that hangs does not)."""
    try:
        return run(cmd, capture_output=True, text=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def revive(run: Callable = subprocess.run) -> str:
    """Start what is down, Docker first and the node at a later call; what was done."""
    if works(["docker", "version", "--format", "{{.Server.Version}}"], run):
        done = "started" if works(["docker", "start", NODE], run) else "could not start"
        return f"Docker runs; {done} {NODE}"
    if sys.platform != "win32":
        return "Docker is down: start it by hand"
    works(["explorer.exe", str(DOCKER_DESKTOP)], run)   # not this process's child: it outlives the guard
    return "asked for Docker Desktop to start"


def wait_ready(check: Callable[[], list[str]], revive: Callable[[], str], settle: bool,
               sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> None:
    """Return when check() gives no reason to wait: at once, or, when `settle` or after any
    reason, once it has given none for SETTLE_S (a restarted cluster first reports the state
    it had before it stopped)."""
    clean_since, revived, last = None, -math.inf, []
    while True:
        found, now = check(), clock()
        if found and found != last:
            say("waiting: " + "; ".join(found))
        if found:
            settle, clean_since = True, None
        elif clean_since is None:
            clean_since = now
        if DOWN in found and now - revived >= REVIVE_S:
            revived = now
            say(revive())
        if not found and (not settle or now - clean_since >= SETTLE_S):
            return
        last = found
        sleep(CHECK_S)


def clear_load(kubectl: Callable[..., str] = live.kubectl) -> list[str]:
    """Delete every load Job that has not finished, its pod first; their names."""
    jobs = json.loads(kubectl("-n", live.NAMESPACE, "get", "jobs", "-o", "json"))["items"]
    left = [j["metadata"]["name"] for j in jobs if j["metadata"]["name"].startswith("wp17-load-")
            and not (j.get("status", {}).get("succeeded") or j.get("status", {}).get("failed"))]
    for name in left:
        kubectl("-n", live.NAMESPACE, "delete", "job", name, "--cascade=foreground", "--wait=true")
    return left


def guarded(run: Callable, ready: Callable[..., None], clear: Callable[[], list[str]], slower: Callable[[], str],
            sleep: Callable[[float], None] = time.sleep) -> Callable:
    """`run` (the frozen live.run), called once the cluster is ready, no old load runs and the
    host has its reference speed."""
    settle = True   # the first run after a start: the cluster may have just come up

    def wrapped(*args, **kwargs):
        nonlocal settle
        told = False
        while True:
            ready(settle=settle)
            try:
                gone = clear()
            except Exception as err:  # the cluster went away in between: wait for it again
                say(f"the old load could not be cleared ({type(err).__name__}: {err})"[:300])
                settle = True
                continue
            settle = False
            if gone:
                say("deleted a load left running: " + ", ".join(gone))
            slow = slower()
            if not slow:
                return run(*args, **kwargs)
            if not told:
                say("waiting: " + slow)
            told = True
            sleep(SLOW_S)

    return wrapped


def readable(path: Path) -> bool:
    try:
        json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return False
    return True


def set_aside(out: Path) -> None:
    """Before a start: the invalid attempts of an earlier one get names the driver does not write
    again, and a record cut off by a power cut stops standing for its run (which is repeated)."""
    for path in sorted(out.rglob("*.json")):
        if re.fullmatch(r".+\.attempt\d\.invalid\.json", path.name):
            stem = path.stem
        elif re.search(r"\.(invalid|unreadable)\.", path.name) or readable(path):
            continue
        else:
            stem = f"{path.stem}.unreadable"
        stamp = int(path.stat().st_mtime)
        while (kept := path.with_name(f"{stem}.{stamp}.json")).exists():
            stamp += 1
        path.rename(kept)


def limited(attempt: Callable) -> Callable:
    """`attempt` (the frozen pilot.attempt) with the limit of three held over restarts."""
    def wrapped(arm: str, target: float, regime: dict, calibration: Path, path: Path) -> dict | None:
        left = LIMIT - len(list(path.parent.glob(f"{arm}.attempt*.invalid*.json")))
        if left <= 0:
            return None
        pilot.ATTEMPTS = left
        try:
            return attempt(arm, target, regime, calibration, path)
        finally:
            pilot.ATTEMPTS = LIMIT

    return wrapped


@contextlib.contextmanager
def single_instance(lock: Path) -> Iterator[None]:
    """Hold `lock` (the system frees it when the process ends); refuse when another guard does."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a+b") as fh:
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as err:
            raise SystemExit(f"another guard holds {lock.name}: nothing started") from err
        yield


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", type=Path, required=True)
    ap.add_argument("--calibration", type=Path, default=main_runs.CALIBRATION)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    # whole paths: the driver's committed-file check fails on a relative one
    plan, out, calibration = args.plan.resolve(), args.out.resolve(), args.calibration.resolve()
    if not host_speed.REFERENCE.exists():
        raise SystemExit("no main run before host_speed.py has found this host at its calibrated speed")
    with single_instance(out.parent / "main_guard.lock"):
        set_aside(out)
        run, attempt = live.run, pilot.attempt
        live.run = guarded(run, ready=lambda settle: wait_ready(check=check, revive=revive, settle=settle),
                           clear=clear_load, slower=host_speed.slower)
        pilot.attempt = limited(attempt)
        try:
            say(f"{plan.name}: going on from the records in {out}")
            return main_runs.run_plan(plan, out, calibration)
        finally:
            live.run, pilot.attempt = run, attempt


if __name__ == "__main__":
    sys.exit(main())
