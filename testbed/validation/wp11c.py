"""WP11c from its registration to its score, in the order PROTOCOL_V3.md fixes (programme 2).

  prepare  from the draw: the cells, their schedules, their prompts' tokens (a pod of the small tier counts them),
           and every form's predictions. These are committed and time-stamped
           (research/registration/timestamps.py) before any run.
  run      only if that is so, and only if the laptop still has the calibration's speed (its single requests are sent
           once more, and again after a repair: --check NAME): every cell three times (run_cells.py) with the
           processor's clock held as in the calibration (host_clock.py), up to PASSES passes over the runs that are
           not measurements, the single requests again (did the host's speed change?), the runs' data copied into
           the repository, and the score. It can be started again after a stop: finished runs are kept.

    python wp11c.py prepare
    python wp11c.py run [--check before]      # for the laptop: tools/detach.py + tools/keepawake.py
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Mapping, Sequence

HERE = Path(__file__).resolve().parent
TESTBED = HERE.parent
REGISTRATION = TESTBED.parent / "research" / "registration"
for p in (HERE, REGISTRATION):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run_cells  # noqa: E402
import score_queue  # noqa: E402
import small_draw  # noqa: E402
import timestamps  # noqa: E402

PROTOCOL, DRAW, STAMPS = HERE / "PROTOCOL_V3.md", HERE / "draw_v3.json", HERE / "stamps_v3"
CALIBRATION, AFTER = HERE / "calibration_v3", HERE / "calibration_v3_after"
CELLS, INPUTS, TOKENS = HERE / "cells_v3.json", HERE / "inputs_v3", HERE / "prompt_tokens_v3.csv.gz"
PREDICTIONS, OLD = HERE / "predictions_v3.json", HERE / "predictions_v3_wp11b.json"
RUNS, REPORT, PLOT = HERE / "runs_v3", HERE / "VALIDATION_V3.md", HERE / "validation_v3_bland_altman.png"
OUT = TESTBED / "out"
SCHEDULES, RAW = OUT / "schedules_v3", OUT / "validation_v3"
PROMPT_OFFSET = 50_000          # no earlier cell or calibration read a turn between here and 100,000
PROMPT_STRIDE = 1_000           # a block of its own for every cell
PASSES = 3
RUN_FILES = ("k6-samples.csv.gz", "k6-summary.json", "check.json", "run.json")
CAMPAIGN_FILES = ("actuator.jsonl", "clock.csv")
SPEED_TOLERANCE = 0.05          # of the calibration's line, for either tier's single requests
DRIFT_POINTS = ("warm", "small_alone_last", "mid_alone_last")


def tool(name: str, *args: object) -> list[str]:
    return [sys.executable, name, *map(str, args)]


def derived_seeds(master: str) -> dict[str, int]:
    return {what: small_draw.seed_of(master, f"WP11c {what}") for what in ("cells", "schedules")}


def prepare_steps(seeds: Mapping[str, int]) -> list[list[str]]:
    return [
        tool("cells.py", "--seed", seeds["cells"], "--out", CELLS),
        tool("cell_schedules.py", "cells", "--cells", CELLS, "--curves", CALIBRATION, "--out", SCHEDULES,
             "--inputs", INPUTS, "--seed", seeds["schedules"], "--prompt-offset", PROMPT_OFFSET,
             "--prompt-stride", PROMPT_STRIDE),
        tool("prompt_tokens.py", "--schedules", SCHEDULES, "--inputs", INPUTS, "--out", TOKENS),
        tool("predict_queue.py", "--parameters", CALIBRATION / "parameters.json", "--cells", CELLS,
             "--inputs", INPUTS, "--tokens", TOKENS, "--out", PREDICTIONS),
        tool("predict_old.py", "--parameters", CALIBRATION / "parameters.json", "--cells", CELLS,
             "--inputs", INPUTS, "--out", OLD)]


def execute(steps: Sequence[Sequence[str]]) -> None:
    for step in steps:
        print(time.strftime("%H:%M:%S ") + " ".join(Path(x).name for x in step[1:]), flush=True)
        if code := subprocess.call(list(step), cwd=HERE):
            raise SystemExit(f"{step[1]} stopped with exit code {code}")


def check_draw() -> dict:
    """The committed draw, once the protocol's stamps hold and name its T0."""
    times = timestamps.verify(PROTOCOL, STAMPS)
    draw = small_draw.load(PROTOCOL, DRAW)
    if draw["t0"] != timestamps.t0(times):
        raise SystemExit(f"the draw's T0 is {draw['t0']}, the stamps say {timestamps.t0(times)}")
    return draw


def prepare() -> None:
    if CELLS.exists():
        raise SystemExit(f"{CELLS.name} exists: the cells are drawn once")
    execute(prepare_steps(derived_seeds(check_draw()["master_seed"])))


def check_registered() -> None:
    """Protocol, draw, cells and predictions as committed, and both forms of prediction stamped."""
    check_draw()
    for path in (PROTOCOL, DRAW, CELLS, TOKENS, PREDICTIONS, OLD, CALIBRATION / "parameters.json"):
        run_cells.predictions_committed(path)
    for path in (PREDICTIONS, OLD):
        timestamps.verify(path, STAMPS)


def to_redo(raw: Path, order: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    """The runs that are missing or are not measurements."""
    out = []
    for cell, run in order:
        path = raw / f"cell{cell:02d}" / f"run{run}" / "run.json"
        done = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not run_cells.should_skip(done, True):
            out.append((cell, run))
    return out


def keep_runs(raw: Path, kept: Path) -> int:
    """Copy every run's data into the repository: latency, status, tenant and cache outcome of each request, no
    prompt and no key. Replaced runs come too, where no scorer reads them."""
    runs = [x.parent for x in sorted([*raw.glob("cell*/run*/run.json"), *raw.glob("cell*/replaced/*/run.json")])]
    for run in runs:
        target = kept / run.relative_to(raw)
        target.mkdir(parents=True, exist_ok=True)
        for name in RUN_FILES:
            if (run / name).exists():
                shutil.copyfile(run / name, target / name)
    for name in CAMPAIGN_FILES:
        if (raw / name).exists():
            shutil.copyfile(raw / name, kept / name)
    return len(runs)


def cells_step() -> list[str]:
    return tool("run_cells.py", "--cells", CELLS, "--predictions", PREDICTIONS, "--schedules", SCHEDULES,
                "--tokens", OUT / "tokens.json", "--admin-key-file", OUT / "admin-key.txt", "--out", RAW,
                "--hold-clock")


def single_requests(out: Path) -> None:
    """The calibration's single requests once more, unless `out` holds them."""
    if not (out / "meta.json").exists():
        execute([tool("calibrate_queue.py", "--prompts", OUT / "calibration_prompts.json", "--out", out,
                      "--points", *DRIFT_POINTS)])


def check_speed(folder: Path) -> None:
    """No cell runs on a laptop that serves single requests at another speed than the calibration's."""
    single_requests(folder)
    now = {t: s["after"] for t, s in score_queue.alone_speeds(CALIBRATION, folder).items()}
    print(f"single requests against the calibration's line: {now}", flush=True)
    if off := {t: s for t, s in now.items() if not abs(s - 1.0) <= SPEED_TOLERANCE}:
        raise SystemExit(f"this is not the calibrated speed: {off}")


def campaign(check: str) -> None:
    check_registered()
    check_speed(HERE / f"{CALIBRATION.name}_{check}")
    order = run_cells.run_order([c["cell"] for c in json.loads(CELLS.read_text(encoding="utf-8"))["cells"]])
    execute([cells_step()])
    for _ in range(PASSES):
        if not (left := to_redo(RAW, order)):
            break
        print(f"not measurements yet: {left}", flush=True)
        execute([[*cells_step(), "--redo-invalid"]])
    single_requests(AFTER)
    print(f"kept {keep_runs(RAW, RUNS)} runs", flush=True)
    execute([score_step()])


def score_step() -> list[str]:
    return tool("score_queue.py", "--runs", RUNS.name, "--cells", CELLS.name, "--predictions", PREDICTIONS.name,
                "--old", OLD.name, "--calibration", CALIBRATION.name, "--after", AFTER.name,
                "--report", REPORT.name, "--plot", PLOT.name)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=("prepare", "run"))
    ap.add_argument("--check", default="before", help="run: names the folder of the speed check, calibration_v3_NAME")
    args = ap.parse_args(argv)
    prepare() if args.what == "prepare" else campaign(args.check)
    return 0


if __name__ == "__main__":
    sys.exit(main())
