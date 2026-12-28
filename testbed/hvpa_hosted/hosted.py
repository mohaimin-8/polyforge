"""WP17's live code on a hosted machine: smoke, calibration, and one schedule at a time (programme 2).

What runs is testbed/hvpa's own code, which H8 froze: live.py, pilot.py, calibrate_service.py, smoke_live.py, with a
fourth arm (four_arms.py). `fitted` changes, for the length of a block, the arms and only what four cores cannot give
and what a fresh machine makes needless:

  - the load generators (k6, and the calibration's) ask the scheduler for 0.1 core instead of one. The
    calibration's used at most 0.05 of its core on the laptop (testbed/hvpa/DEVIATIONS.md, 16 November). Their
    limit stays one core;
  - the calibration starts a request's thread when the request is due (measure/due_arrivals.py): all of a minute's
    threads at once did not fit its Job (27 December, the third and the fourth calibration);
  - the calibration measures the horizontal points that fit three cores (POINTS), and before the curves: what can
    go wrong on a new machine then does so within minutes;
  - each of its levels starts from an empty service. The old pod of two cores and three new ones do not fit
    together, and the rollout waited for both (27 December, the fifth and the sixth calibration);
  - after a rollout the first request waits SETTLE_S. On these fast machines it could still be sent to the pod that
    was just replaced, and then hung for two minutes (27 December, the second calibration);
  - the smoke check lets a planner's resize find a pod gone that the same decision had scaled away: here such a pod
    can end before the resize reaches it (27 December, the first smoke run). Its size matters to nothing any more;
  - a run is made once. When it is not a measurement, its whole schedule starts again on another machine.

  smoke        one 7-minute run per arm: does the machinery work? No number of it enters anything.
  calibrate    the service's curves and the CPU that the node leaves for it, for research/hvpa/calibration.py.
  pilot-plan   the pilot's schedules (pilot.py's six per live regime) in the form of a plan.
  numbers      the numbers of a plan's schedules, for the workflow's matrix.
  schedule     one schedule of a plan: its arms back to back on this machine. It refuses a machine that is not as
               fast as the calibration's or leaves the service another share of its CPU, and ends with exit code 1
               unless every run is a measurement.

    python hosted.py schedule --plan plan.json --number 7 --calibration DIR --machine machine.json --out runs
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import json
import sys
import time
from pathlib import Path
from typing import Callable, Iterator, Mapping, Sequence

HERE = Path(__file__).resolve().parent
TESTBED = HERE.parent
REPO = TESTBED.parent
for p in (HERE, TESTBED / "hvpa", REPO / "research" / "hvpa"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import calibrate_service as cs  # noqa: E402
import four_arms  # noqa: E402
import live  # noqa: E402
import machine  # noqa: E402
import pilot  # noqa: E402
import smoke_live  # noqa: E402

GENERATOR_CPU, PLANNER_CPU = "100m", 0.25      # what a load generator asks for; hvpa_arms.planner's cores
POINTS = ((2, 1.0), (3, 1.0), (6, 0.5), (8, 0.25))   # (pods, cores per pod), at most three cores
SPEED_TOLERANCE = 0.10    # of the calibration machine's, as host_speed.TOLERANCE for the laptop
NODE_TOLERANCE = 0.01     # cores
PILOT_COPIES = 2          # schedules of the pilot in every regime
SETTLE_S = 15.0
CALIBRATION, MACHINE = "calibration.json", "machine.json"      # in a calibration's folder
DUE_ARRIVALS = HERE / "measure" / "due_arrivals.py"


def smaller(make: Callable[..., dict]) -> Callable[..., dict]:
    """The same Job, its container asking for GENERATOR_CPU; the limit stays."""
    def job(*args: object, **kwargs: object) -> dict:
        made = copy.deepcopy(make(*args, **kwargs))
        made["spec"]["template"]["spec"]["containers"][0]["resources"]["requests"]["cpu"] = GENERATOR_CPU
        return made
    return job


def with_due_arrivals(make: Callable[..., dict]) -> Callable[..., dict]:
    """The calibration's Job, smaller, with DUE_ARRIVALS as its program: that runs cpu_curve.py."""
    def job(*args: object, **kwargs: object) -> dict:
        made = smaller(make)(*args, **kwargs)
        container = made["spec"]["template"]["spec"]["containers"][0]
        container["command"] = [f"/m/{DUE_ARRIVALS.name}" if part == "/m/cpu_curve.py" else part
                                for part in container["command"]]
        return made
    return job


def shipping_it(kubectl: Callable[..., str]) -> Callable[..., str]:
    """kubectl, putting DUE_ARRIVALS into the config map of the calibration's code."""
    def ask(*args: str, **kwargs: object) -> str:
        more = (f"--from-file={DUE_ARRIVALS}",) if args[:2] == ("create", "configmap") else ()
        return kubectl(*args, *more, **kwargs)
    return ask


def emptied(rollout: Callable[..., None]) -> Callable[..., None]:
    """The rollout, once every pod of the service has gone."""
    def from_none(*args: object, **kwargs: object) -> None:
        cs.kubectl("scale", "deployment/cpuburn", "--replicas=0")
        cs.kubectl("wait", "--for=delete", "pod", "--selector=app.kubernetes.io/name=cpuburn", "--timeout=300s")
        rollout(*args, **kwargs)
    return from_none


def settled(rollout: Callable[..., None]) -> Callable[..., None]:
    """The rollout, then SETTLE_S for the cluster's network to learn of it."""
    def and_wait(*args: object, **kwargs: object) -> None:
        rollout(*args, **kwargs)
        time.sleep(SETTLE_S)
    return and_wait


def acts_on_pods(decision: Mapping) -> list:
    """A planner decision's acts, but for the resizes that found a pod gone which the decision had scaled away."""
    scaled_away, kept = decision["replicas"] - decision["next"][0], []
    for act in decision["acts"]:
        if act[0] == "resize" and act[-1] == 404 and scaled_away > 0:
            scaled_away -= 1
        else:
            kept.append(act)
    return kept


def on_pods(check: Callable[..., list[str]]) -> Callable[..., list[str]]:
    """smoke_live.planner_checks on those acts."""
    return lambda decisions, base_rps: check([{**d, "acts": acts_on_pods(d)} for d in decisions], base_rps)


@contextlib.contextmanager
def fitted() -> Iterator[None]:
    """testbed/hvpa's modules fitted to a hosted machine inside the block."""
    reserve = cs.cpu_cores(GENERATOR_CPU) + PLANNER_CPU
    with four_arms.changed(
            (live, "k6_job", smaller(live.k6_job)), (cs, "job", with_due_arrivals(cs.job)),
            (cs, "kubectl", shipping_it(cs.kubectl)), (cs, "REPLICA_POINTS", POINTS), (cs, "LIVE_RESERVE", reserve),
            (pilot, "ATTEMPTS", 1), (cs, "set_level", settled(emptied(cs.set_level))),
            (live, "reset", settled(live.reset)), (smoke_live, "planner_checks", on_pods(smoke_live.planner_checks)),
            (pilot, "ARMS", four_arms.ARMS), (pilot, "ORDERS", four_arms.ORDERS),
            (pilot, "contrasts", four_arms.contrasts)):
        yield


def node_free(ask: Callable[..., str] = live.kubectl) -> dict:
    """What the node leaves for the service, as the calibration counts it (calibrate_service.free_cpu)."""
    node = json.loads(ask("get", "nodes", "-o", "json"))["items"][0]
    return cs.free_cpu(node, json.loads(ask("get", "pods", "-A", "-o", "json"))["items"])


def pilot_plan(predictions: Mapping) -> dict:
    """PILOT_COPIES schedules in every regime of the twin's grid. Schedule k has shape k mod 6, seed k and
    four_arms.order(k), and no two regimes share a k: 18 schedules hold every shape three times."""
    import workloads

    shapes, regimes = workloads.all_shapes(), four_arms.regimes(four_arms.every_regime(predictions))

    def schedule(k: int) -> dict:
        return {"k": k, "shape": shapes[k % len(shapes)], "order": list(four_arms.order(k)), "seed": k}
    return {"design": "The live pilot on hosted machines: every regime of the twin's grid, four arms",
            "regimes": [{"width": w, "sigma": s, "targets": targets,
                         "schedules": [schedule(place + copy * len(regimes)) for copy in range(PILOT_COPIES)]}
                        for place, (w, s, targets, _) in enumerate(regimes)]}


def numbered(plan: Mapping) -> list[tuple[dict, dict]]:
    """Every (regime, schedule) of a plan, in the plan's order: a schedule's number is its place here."""
    return [(r, sc) for r in plan["regimes"] for sc in r["schedules"]]


def refusal(now: Mapping, free: Mapping, calibration: Path) -> str | None:
    """Why this machine is not the one that was calibrated, if so."""
    then = json.loads((calibration / MACHINE).read_text(encoding="utf-8"))
    if not machine.as_fast(now, then, SPEED_TOLERANCE):
        return f"the machine hashes {now['sha256_mb_s']} MB/s, the calibration's {then['sha256_mb_s']}"
    cores = json.loads((calibration / CALIBRATION).read_text(encoding="utf-8"))["node_cpu"]
    if abs(free["node_cpu"] - cores) > NODE_TOLERANCE:
        return f"the node leaves {free['node_cpu']:.2f} cores for the service, the calibration's {cores:.2f}"
    return None


def run_schedule(plan: Mapping, number: int, calibration: Path, out: Path) -> list[str]:
    """The arms of one schedule, back to back; the names of those without a measurement."""
    import service_plant

    regime, sc = numbered(plan)[number]
    plant = service_plant.from_calibration(calibration)
    demand = live.schedule(sc["shape"], regime["sigma"], sc["seed"], plant.slo_s, plant)
    js = pilot.run_schedule(out, regime["width"], regime["sigma"], sc["k"], regime["targets"], demand, calibration,
                            arms=tuple(sc["order"]))
    return [arm for arm in sc["order"] if arm not in js]


def rate_checks(objects: Mapping) -> list[str]:
    """Why the objects of A2 at a run's end show that KEDA or the VPA did not work (empty: both did)."""
    read = [m.get("external", {}).get("current", {}).get("averageValue", "0")
            for status in objects["hpa"] for m in status.get("currentMetrics") or []]
    advised = [c for status in objects["vpa"]
               for c in (status.get("recommendation") or {}).get("containerRecommendations") or []]
    return [*([] if any(live.cpu_cores(rate) > 0 for rate in read) else ["the HPA read no request rate (KEDA)"]),
            *([] if advised else ["the VPA had no recommendation by the run's end"])]


def smoke_arm(arm: str, target: float, regime: dict, base_rps: float) -> dict:
    """smoke_live.run_arm, and for A2 what its HPA and its VPA had read."""
    rec = smoke_live.run_arm(arm, target, regime, base_rps)
    if arm != "A2" or rec.get("error"):
        return rec
    objects = smoke_live.a1_objects()
    rec = {**rec, "objects": objects, "problems": [*rec["problems"], *rate_checks(objects)]}
    (smoke_live.OUT / f"{arm}.json").write_text(json.dumps(rec, indent=1, default=str), encoding="utf-8")
    return rec


def smoke(calibration: Path, predictions: Path, out: Path) -> int:
    """smoke_live.py's check with its files and folders given; 1 when an arm's check fails."""
    import run_pilot
    import service_plant
    import workloads

    run_pilot.CALIBRATION, smoke_live.OUT, smoke_live.SCRATCH = calibration, out, out / "scratch"
    targets = smoke_live.pilot_targets(json.loads(predictions.read_text(encoding="utf-8")))
    plant = service_plant.from_calibration(calibration)
    regime, base = smoke_live.smoke_regime(plant), workloads.base_rps(plant)
    recs = [smoke_arm(arm, float(targets[arm]), regime, base) for arm in pilot.ARMS]
    return smoke_live.write(smoke_live.report(recs, base, ""), 1 if any(r["problems"] for r in recs) else 0)


def schedule(args: argparse.Namespace) -> int:
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    regime, sc = numbered(plan)[args.number]
    now, free = json.loads(args.machine.read_text(encoding="utf-8")), node_free()
    place = pilot.record_path(args.out, regime["width"], regime["sigma"], sc["k"], "A4").parent
    place.mkdir(parents=True, exist_ok=True)
    (place / MACHINE).write_text(json.dumps({**now, "node": free}, indent=1) + "\n", encoding="utf-8", newline="\n")
    if why := refusal(now, free, args.calibration):
        print(f"no run on this machine: {why}")
        return 1
    missing = run_schedule(plan, args.number, args.calibration / CALIBRATION, args.out)
    print(f"schedule {args.number} (w{regime['width']} s{regime['sigma']} k{sc['k']}): "
          + (f"no measurement of {', '.join(missing)}" if missing else "every arm measured"))
    return 1 if missing else 0


def calibrate(out: Path) -> int:
    """calibrate_service.main twice: the horizontal points alone, then what is still missing."""
    with four_arms.changed((cs, "LEVELS", ())):
        cs.main(["--out", str(out)])
    return cs.main(["--out", str(out)])


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, options in (("smoke", ("calibration", "predictions", "out")), ("calibrate", ("out",)),
                          ("pilot-plan", ("predictions", "out")), ("numbers", ("plan",)),
                          ("schedule", ("plan", "calibration", "machine", "out"))):
        one = sub.add_parser(name)
        for option in options:
            one.add_argument(f"--{option}", type=Path, required=True)
        if name == "schedule":
            one.add_argument("--number", type=int, required=True)
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.cmd == "numbers":
        print(json.dumps(list(range(len(numbered(json.loads(args.plan.read_text(encoding="utf-8"))))))))
        return 0
    if args.cmd == "pilot-plan":
        plan = pilot_plan(json.loads(args.predictions.read_text(encoding="utf-8")))
        args.out.write_text(json.dumps(plan, indent=1) + "\n", encoding="utf-8", newline="\n")
        return 0
    with fitted():
        if args.cmd == "calibrate":
            return calibrate(args.out)
        return smoke(args.calibration, args.predictions, args.out) if args.cmd == "smoke" else schedule(args)


if __name__ == "__main__":
    sys.exit(main())
