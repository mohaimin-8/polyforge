"""H11's steps, one command each (programme 2). .github/workflows/h11.yml runs them on GitHub's machines.

  tune         one shard of the tuning in the twin (h11_plan.tuning_jobs);
  choose       all shards' rows -> the settings of the seven arms, and the rows in one file;
  pilot-plan   the pilot's 18 schedules: every shape at every volatility once;
  main-plan    the registered campaign's schedules, from the draw that follows its protocol (small_draw.py);
  predict      what both twins expect of every run of a plan;
  numbers      the numbers of a plan's schedules, for the workflow's matrix;
  smoke        one arm for seven minutes on this machine, and once more right after it: does the machinery work, and
               does a run leave anything behind for the next? No number of it is used;
  schedule     one schedule of a plan on this machine: its seven arms back to back. It refuses a machine that is not
               like the calibration's (`refusal`), and ends with exit code 1 at the first run that is not a
               measurement: the whole schedule then starts again on another machine.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "hvpa_hosted", HERE.parents[1] / "research" / "registration"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import h11_plan  # noqa: E402
import h11_run  # noqa: E402
import hosted  # noqa: E402
import machine  # noqa: E402
import seven_arms  # noqa: E402
import small_draw  # noqa: E402

PROTOCOL = HERE / "PROTOCOL_H11.md"
PILOT_SEED = 20261228
SMOKE_SIGMA = "0.2"                  # whose settings the check of the machinery takes
SPEED_TOLERANCE = 0.05               # of the calibration machine's hashing


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, what: Mapping, indent: int | None = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(what, indent=indent) + "\n", encoding="utf-8", newline="\n")


def tune(args: argparse.Namespace) -> int:
    rows = h11_plan.on_all_cores(h11_plan.tried, h11_plan.tuning_jobs(h11_plan.PLANT)[args.shard::args.of])
    pd.DataFrame(rows).to_csv(args.out, index=False)
    return 0


def choose(args: argparse.Namespace) -> int:
    """The rows in the order of the jobs, whichever machine made them."""
    order = {(j.arm, h11_plan.written(j.setting), j.sigma, j.shape, j.seed): n
             for n, j in enumerate(h11_plan.tuning_jobs(h11_plan.PLANT))}
    rows = pd.concat([pd.read_csv(f, dtype={"setting": str}) for f in sorted(args.rows.rglob("rows-*.csv.gz"))])
    at = [order[key] for key in zip(rows["arm"], rows["setting"], rows["sigma"], rows["shape"], rows["seed"])]
    if sorted(at) != list(range(len(order))):
        raise SystemExit(f"{len(at)} runs, {len(order)} were asked for")
    rows = rows.iloc[np.argsort(at)]
    args.kept.parent.mkdir(parents=True, exist_ok=True)
    rows.to_csv(args.kept, index=False, compression={"method": "gzip", "mtime": 1})
    write(args.out, h11_plan.choose(rows))
    return 0


def pilot_plan(args: argparse.Namespace) -> int:
    write(args.out, h11_plan.plan("H11's pilot: every shape at every volatility once", read(args.settings), 1,
                                  np.random.default_rng(PILOT_SEED)))
    return 0


def main_plan(args: argparse.Namespace) -> int:
    if args.out.exists():
        raise SystemExit(f"{args.out} exists: the schedules are drawn once")
    seed = small_draw.seed_of(small_draw.load(PROTOCOL, args.draw)["master_seed"], "H11 schedules")
    write(args.out, h11_plan.plan(f"H11: every shape at every volatility {args.copies} times", read(args.settings),
                                  args.copies, np.random.default_rng(seed)))
    return 0


def predict(args: argparse.Namespace) -> int:
    h11_plan.predictions(read(args.plan)).to_csv(args.out, index=False, float_format="%.8g", lineterminator="\n")
    return 0


def numbers(args: argparse.Namespace) -> int:
    print(json.dumps([s["number"] for s in read(args.plan)["schedules"]]))
    return 0


def refusal(now: Mapping, free: Mapping) -> str | None:
    """Why this machine is not like the one that was calibrated, if so. GitHub gives two kinds of Arm machine whose
    hashing differs by 5%: the first pilot ran on both, with the calibration of one."""
    then = read(h11_plan.CALIBRATION / hosted.MACHINE)
    here, there = (m["processor"]["Model name"] for m in (now, then))
    if here != there:
        return f"the processor is a {here}, the calibration's a {there}"
    if not machine.as_fast(now, then, SPEED_TOLERANCE):
        return f"the machine hashes {now['sha256_mb_s']} MB/s, the calibration's {then['sha256_mb_s']}"
    if abs(free["node_cpu"] - h11_plan.PLANT.node_cpu) > hosted.NODE_TOLERANCE:
        return f"the node leaves {free['node_cpu']:.2f} cores for the service, not {h11_plan.PLANT.node_cpu:.2f}"
    return None


def machine_or_reason(args: argparse.Namespace, place: Path) -> str | None:
    """Keep what this machine is; why it cannot be used, if so."""
    with hosted.fitted():
        now, free = read(args.machine), hosted.node_free()
    write(place / hosted.MACHINE, {**now, "node": free})
    return refusal(now, free)


def one(arm: str, setting: Sequence[float], demand: Mapping, place: Path) -> dict:
    """The log says whether the run counts, and nothing of how the arm did: nobody reads a result by accident."""
    rec = h11_run.run(arm, setting, demand, h11_plan.PLANT, h11_plan.CALIBRATION / hosted.CALIBRATION)
    write(place / f"{arm}.json", rec, indent=None)
    print(json.dumps({k: rec.get(k) for k in ("arm", "setting", "requests", "controllers_s", "problems")}), flush=True)
    return rec


def schedule(args: argparse.Namespace) -> int:
    plan = read(args.plan)
    asked, place = plan["schedules"][args.number], args.out / str(args.number)
    if why := machine_or_reason(args, place):
        print(f"no run on this machine: {why}")
        return 1
    for arm in asked["order"]:
        rec = one(arm, plan["settings"][f"{asked['sigma']:g}"][arm], h11_plan.demand(asked), place)
        if rec["problems"]:
            print(f"schedule {args.number} ends: {arm} is not a measurement")
            return 1
    return 0


def smoke(args: argparse.Namespace) -> int:
    if why := machine_or_reason(args, args.out):
        print(f"no run on this machine: {why}")
        return 1
    for turn in ("first", "second"):
        rec = one(args.arm, read(args.settings)[SMOKE_SIGMA][args.arm], h11_plan.smoke_demand(), args.out / turn)
        if rec["problems"]:
            return 1
        moved = len({tuple(r[1:4:2]) for r in rec["readings"]}) > 1      # pods and cores
        if moved == (args.arm == "fixed"):
            print("the service moved" if moved else "the service never moved")
            return 1
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, does, paths in (("tune", tune, ("out",)), ("choose", choose, ("rows", "out", "kept")),
                              ("pilot-plan", pilot_plan, ("settings", "out")),
                              ("main-plan", main_plan, ("settings", "draw", "out")),
                              ("predict", predict, ("plan", "out")),
                              ("numbers", numbers, ("plan",)), ("smoke", smoke, ("settings", "machine", "out")),
                              ("schedule", schedule, ("plan", "machine", "out"))):
        this = sub.add_parser(name)
        this.set_defaults(does=does)
        for path in paths:
            this.add_argument(f"--{path}", type=Path, required=True)
        for number in {"tune": ("shard", "of"), "schedule": ("number",), "main-plan": ("copies",)}.get(name, ()):
            this.add_argument(f"--{number}", type=int, required=True)
        if name == "smoke":
            this.add_argument("--arm", choices=seven_arms.ARMS, required=True)
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    return args.does(args)


if __name__ == "__main__":
    sys.exit(main())
