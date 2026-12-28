"""The planner pod of H11's live runs (programme 2): one program for all its planners.

Every 30 s it reads the request rate of the last 30 s and the requests in the service from Prometheus, and the pods
from the Kubernetes API, lets outlook.py choose, and acts. The calls to the API, the order of the moves (CPU is freed
before it is taken) and the resizing of new pods between two decisions are those of H8's pod
(testbed/hvpa/planner/planner_pod.py, unchanged). Different from it:

  - the choice is outlook.py's: with or without memory of the requests that wait, at the rate times a headroom;
  - pods that the node has refused (phase Failed, reason OutOfcpu) stay on the API's list. They are not counted;
  - the clock starts with the load: the first decision comes one rate window after the first request was seen;
  - when Prometheus or the API does not answer, that is logged and the next decision is made in its turn.

Standard library only. One JSON line per event on stdout.

    python planner_h11.py --way joint --model remembers --width 2 --headroom 1.5 --kappa 1e-5 \
        --calibration /m/calibration.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, NamedTuple, Sequence

import lattice
import outlook
import planner_pod
import service_plant
from planner_pod import RATE_QUERY, RATE_WINDOW_S, RECONCILE_S, pod_cpu

WAITING_QUERY = "sum(cpuburn_in_flight)"
PROMETHEUS = "http://prometheus.pf-hvpa:9090"


class Settings(NamedTuple):
    way: str
    remembers: bool
    width: int
    headroom: float
    kappa: float


class Cluster(planner_pod.Kube):
    """H8's calls, without the pods that are dead."""

    def pods(self) -> list[dict]:
        return [p for p in super().pods() if p.get("status", {}).get("phase") in ("Pending", "Running")]


def serves(pod: dict) -> bool:
    return any(c["type"] == "Ready" and c["status"] == "True" for c in pod.get("status", {}).get("conditions", []))


def asked(base: str, query: str, opener: Callable = urllib.request.urlopen) -> float:
    """The value of a query that has one number for an answer; 0 while there is none."""
    url = f"{base.rstrip('/')}/api/v1/query?" + urllib.parse.urlencode({"query": query})
    with opener(url, timeout=10) as answer:
        result = json.loads(answer.read())["data"]["result"]
    return float(result[0]["value"][1]) if result else 0.0


class Planner(planner_pod.PlannerPod):
    def __init__(self, kube: planner_pod.Kube, plant: service_plant.Plant, settings: Settings,
                 rate: Callable[[], float], waiting: Callable[[], float], log: Callable[[dict], None]) -> None:
        super().__init__(kube, plant, settings.width, settings.way == "joint", rate, log)
        self.settings, self.waiting = settings, waiting

    def choose(self, seen: outlook.Seen) -> tuple[outlook.Pair, dict]:
        s = self.settings
        return outlook.decide(self.plant, seen, s.width, s.way, s.remembers, s.kappa)

    def decide_and_act(self, now: float) -> dict:
        rate, waiting, pods, r = self.rate(), self.waiting(), self.kube.pods(), self.kube.replicas()
        c = self.target_cpu if self.target_cpu is not None else pod_cpu(pods[0])
        seen = outlook.Seen(rate * self.settings.headroom, waiting, sum(map(serves, pods)), r, c)
        began = time.perf_counter()
        (n, cores), info = self.choose(seen)
        took, acts = time.perf_counter() - began, []
        if n < r:
            acts.append(("scale", n, self.kube.scale(n)))
            pods = self.kube.pods()
        if cores < c:
            acts += [("resize", *done) for done in self.resize_all(cores, pods)]
        if n > r:
            acts.append(("scale", n, self.kube.scale(n)))
        if cores > c:
            acts += [("resize", *done) for done in self.resize_all(cores, pods)]
        if n > r:                        # new pods come at the template's size
            acts += [("resize", *done) for done in self.resize_all(cores, self.kube.pods())]
        self.target_cpu = cores
        rec = {"event": "decision", "t": now, **seen._asdict(), "next": (n, cores), "acts": acts,
               "took_s": round(took, 4), **info}
        self.log(rec)
        return rec


def loop(planner: Planner, now: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep) -> None:
    """Decide for ever, every lattice.PLAN_S seconds from a rate window after the load was first seen."""
    due: float | None = None
    while True:
        t = now()
        try:
            if due is None:
                due = t + RATE_WINDOW_S if planner.rate() > 0 else None
            elif t >= due:
                due += lattice.PLAN_S    # first, so that a decision that fails is not tried again at once
                planner.decide_and_act(t)
            else:
                planner.reconcile(t)
        except (OSError, LookupError, ValueError) as err:
            planner.log({"event": "error", "t": t, "error": f"{type(err).__name__}: {err}"[:300]})
        sleep(RECONCILE_S if due is None else min(RECONCILE_S, max(0.0, due - now())))


def arguments(argv: Sequence[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--way", choices=outlook.WAYS, required=True)
    ap.add_argument("--model", choices=("remembers", "forgets"), required=True)
    ap.add_argument("--width", type=int, required=True)
    ap.add_argument("--headroom", type=float, required=True)
    ap.add_argument("--kappa", type=float, required=True)
    ap.add_argument("--calibration", type=Path, required=True)
    return ap.parse_args(argv)


def settings(args: argparse.Namespace) -> Settings:
    return Settings(args.way, args.model == "remembers", args.width, args.headroom, args.kappa)


def main(argv: Sequence[str] | None = None) -> int:
    args = arguments(argv)
    plant = service_plant.from_calibration(args.calibration)
    loop(Planner(Cluster.in_cluster(), plant, settings(args), lambda: asked(PROMETHEUS, RATE_QUERY),
                 lambda: asked(PROMETHEUS, WAITING_QUERY), lambda rec: print(json.dumps(rec), flush=True)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
