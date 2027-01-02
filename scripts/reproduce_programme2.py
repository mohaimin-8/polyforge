"""Regenerate programme 2's reports from committed data and check them against
the committed text (the programme-2 counterpart of scripts/reproduce.py).

Each step rebuilds one report from data already in the repository (no
simulation is re-run unless noted), then `git diff` says whether the report
changed. A report that changes is drift: either the data, the code or the
committed text no longer agree. Steps that need files the repository does
not ship (downloaded datasets, third-party code) are skipped when the files
are absent, and say so.

On another platform the last digits of floating-point results can differ
(2026-11-17, GitHub's Linux runners against the Windows laptop that wrote the
records: at most 9e-9 relative, in plant 2's seeded bootstrap fits). A report
whose text is unchanged and whose numbers all agree within TOLERANCE is
reported as `numeric` and passes; any other change, and any binary file, is
drift. `--strict` asks for byte identity, the claim on the records' own
platform.

Some steps write files besides their report, and those are not compared: WP5's
specification curve rebuilds full/curve_effects.csv.gz and full_spec_curve.png
from WP9's runs, the specification curve pilot redraws spec_curve_pilot.png, and
the WP11 and WP11b scores redraw their Bland-Altman plots. Off the platform
that wrote them, their last digits and the images' bytes (fonts, metadata) can
differ while every report stays identical: on Linux on 2026-11-20,
curve_effects.csv.gz, spec_curve_pilot.png and both Bland-Altman plots
(`git checkout -- <file>` restores the record). WP5's Sobol rebuild reads its
committed runs exactly and, since 2026-11-20, no longer writes them back.

    python scripts/reproduce_programme2.py            # every step
    python scripts/reproduce_programme2.py --strict   # numbers byte for byte too
    python scripts/reproduce_programme2.py --list     # the steps, run nothing

It runs only in a git checkout of the repository: the comparison reads the committed text through
git, and before 2026-11-20 a run outside one (the deposit's repository/, a git archive) read every
report as identical. In the deposit, commit the shipped files once first: git init -q && git add -A
&& git -c user.name=deposit -c user.email=deposit@invalid commit -qm deposit
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

NUMBER = re.compile(rb"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
TOLERANCE = 1e-6   # relative; the cross-platform differences seen are 1e-16 to 9e-9
NOT_A_CHECKOUT = ("not a git checkout of this repository: every rebuilt report is compared with the committed "
                  "text through git, and without it each comparison would read as identical. In the deposit's "
                  "repository/ folder, commit the shipped files once first: git init -q && git add -A && "
                  "git -c user.name=deposit -c user.email=deposit@invalid commit -qm deposit")

REPO = Path(__file__).resolve().parents[1]
R = REPO / "research"
T = REPO / "testbed"

# WP9's committed campaigns (research/comparators/full and pilot), each report rebuilt from its records
WP9_CAMPAIGNS = [
    "full/plantA_native_large_s120_enforced_4fed2d72", "full/plantA_own_large_s120_enforced_ca352ebd",
    "full/plantA_own_large_s120_plant_e127c3ed", "full/plantB_native_large_s120_enforced_66059292",
    "full/plantB_own_large_s120_enforced_58b57ad3", "full/plantB_own_large_s120_plant_364b32ea",
    "pilot/plantA_own_large_s120_enforced_9e5754fd", "pilot/plantB_own_large_s120_enforced_f20c8e34",
]

VECTORS = "../../research/cachereplay/data/vectors/gateway/train-00000-of-00006-4feeb3f83346a0e9.f32.npy"

# (name, working directory, command, reports checked, files required beyond the repository)
STEPS = [
    ("plant 2 constants", R / "plant2", ["plant.py"], ["CONSTANTS.md"], []),
    ("plant 2 fits (seeded bootstrap)", R / "plant2", ["fits.py"], ["FITS.md", "data/fits.json"], []),
    ("theory property checks", R / "theory", ["property_check.py", "report"], ["PROPERTY_CHECKS.md"], []),
    ("WP1 headroom pilot report", R / "theory", ["headroom_pilot.py", "--report-only"], ["HEADROOM_PILOT.md"], []),
    ("WP3 index pilot report", R / "theory", ["index_pilot.py", "--report-only"], ["INDEX_PILOT.md"], []),
    ("WP4 dose-response pilot report", R / "theory", ["dose_response_pilot.py", "--report-only"],
     ["DOSE_RESPONSE_PILOT.md"], []),
    ("population report", R / "population", ["population.py"], ["POPULATION.md", "data/population.json"], []),
    ("Morris screen report", R / "sensitivity", ["morris_pilot.py", "--trajectories", "10", "--report-only"],
     ["MORRIS_PILOT.md"], []),
    ("gate reach report", R / "controls", ["gate_reach.py", "--report-only"], ["GATE_REACH.md"], []),
    ("WP22 negative control report", R / "controls", ["negative_control.py", "--report-only"],
     ["NEGATIVE_CONTROL.md"], []),
    ("WP22 negative control smoke report", R / "controls", ["negative_control.py", "--smoke", "--report-only"],
     ["NEGATIVE_CONTROL_SMOKE.md"], []),
    ("random-half check", R / "controls", ["random_sample_check.py"], ["RANDOM_SAMPLE_CHECK.md"], []),
    ("WP22 adversarial search report", R / "controls", ["adversarial_search.py", "--report-only"],
     ["ADVERSARIAL_SEARCH.md"], []),
    ("WP22 adversarial search smoke report", R / "controls", ["adversarial_search.py", "--smoke", "--report-only"],
     ["ADVERSARIAL_SMOKE.md"], []),
    ("WP9 sample sizes", R / "comparators", ["sample_size.py"], ["SAMPLE_SIZE.md"], []),
    ("WP9 campaign reports", R / "comparators", ["rerender.py", *WP9_CAMPAIGNS],
     [f"{c}/report.md" for c in WP9_CAMPAIGNS], []),
    ("specification curve pilot", R / "speccurve", ["pilot_curve.py"], ["SPEC_CURVE_PILOT.md"], []),
    ("RouterBench tiers", R / "tierquality", ["tiers.py"], ["TIERS.md", "tier_summary.json"],
     ["data/routerbench_0shot.pkl", "data/routerbench_5shot.pkl"]),
    ("RouteBalance results", R / "external" / "routebalance", ["-I", "analyse.py", "report"], ["RESULTS.md"],
     ["upstream/route-balance-ac49feb0e46662223ed6cb0b638bf2bbe705deb2/data/labels/qwen_eval.jsonl"]),
    ("WP7 self-hosted quality", R / "tierquality", ["selfhosted.py", "report"],
     ["SELFHOSTED.md", "selfhosted_summary.json"], ["data/selfhosted_answers.csv", "data/arc_challenge_test.parquet"]),
    ("WP17 twin pilot report", R / "hvpa", ["twin_pilot.py", "--report-only"], ["TWIN_PILOT.md"], []),
    ("WP17 plant fit", R / "hvpa", ["calibration.py", "--curves", "calibration_curves", "--node-cpu-file",
                                    "calibration_curves/node_cpu.json", "--out", "calibration.json"],
     ["calibration.json"], ["calibration_curves/node_cpu.json"]),
    ("WP17 twin predictions (a simulation)", R / "hvpa", ["twin_predict.py", "--calibration", "calibration.json",
                                                          "--out", "predictions.json"],
     ["predictions.json"], ["calibration_curves/node_cpu.json", "predictions.json"]),
    ("WP17 tuning-grid edge (a light simulation)", R / "hvpa", ["grid_edge.py"], ["GRID_EDGE.md"],
     ["predictions.json"]),
    ("WP17 live pilot report", R / "hvpa", ["../../testbed/hvpa/pilot.py", "--report-only", "--predictions",
                                            "predictions.json", "--calibration", "calibration.json", "--out",
                                            "../../testbed/hvpa/pilot_runs", "--report", "PILOT_LIVE.md"],
     ["PILOT_LIVE.md"], ["PILOT_LIVE.md", "../../testbed/hvpa/pilot_runs"]),
    ("WP11 predictions", T / "validation", ["predict.py", "--calibration", "calibration"], ["predictions.json"],
     [VECTORS]),
    ("WP11 score", T / "validation", ["score.py", "--runs", "runs"], ["VALIDATION.md"], ["runs/actuator.jsonl"]),
    ("WP11 error breakdown", T / "validation", ["diagnose.py", "--runs", "runs"], ["DIAGNOSE.md"],
     ["runs/actuator.jsonl"]),
    ("WP11 host coupling (exploratory)", T / "validation", ["coupling.py", "--runs", "runs"], ["COUPLING.md"],
     ["runs/actuator.jsonl"]),
    ("WP11b predictions (fitted replica scaling)", T / "validation",
     ["predict.py", "--calibration", "calibration", "--cells", "cells_v2.json", "--inputs", "inputs_v2",
      "--replica-scaling", "fitted", "--out", "predictions_v2.json"], ["predictions_v2.json"],
     [VECTORS]),
    ("WP11b score", T / "validation", ["score.py", "--runs", "runs_v2", "--cells", "cells_v2.json", "--predictions",
                                       "predictions_v2.json", "--report", "VALIDATION_V2.md", "--plot",
                                       "validation_v2_bland_altman.png"], ["VALIDATION_V2.md"],
     ["runs_v2/actuator.jsonl"]),
    ("WP11b error breakdown", T / "validation", ["diagnose.py", "--runs", "runs_v2", "--cells", "cells_v2.json",
                                                 "--predictions", "predictions_v2.json", "--out", "DIAGNOSE_V2.md"],
     ["DIAGNOSE_V2.md"], ["runs_v2/actuator.jsonl"]),
    ("WP5 Morris screen, r = 20", R / "sensitivity", ["morris_pilot.py", "--trajectories", "20", "--crn",
                                                     "--report-only"], ["MORRIS_r20_crn.md"],
     ["data/morris_runs_r20_crn.csv.gz"]),
    ("WP5 Sobol indices", R / "sensitivity", ["sobol.py", "--report-only"], ["SOBOL.md"], ["data/sobol_runs.csv.gz"]),
    ("WP5 specification curve, arms re-selected", R / "speccurve", ["full_curve.py", "curve"],
     ["FULL_SPEC_CURVE.md"], ["full/curve_effects.csv.gz"]),
    ("WP12 regimes (a light simulation)", T / "wp12", ["plans.py", "regimes", "--calibration",
                                                        "../validation/calibration", "--scaling", "recorded"],
     ["regimes.json"], ["regimes.json"]),
    ("WP12 tuning selection", T / "wp12", ["plans.py", "tune", "--calibration", "../validation/calibration",
                                           "--scaling", "recorded", "--workers", "1"],
     ["tuning/tuned.json"], ["tuning/journal.csv"]),
    ("WP12 plans (a light simulation)", T / "wp12", ["plans.py", "plans", "--calibration",
                                                      "../validation/calibration", "--scaling", "recorded"],
     ["plans.json"], ["plans.json"]),
    ("WP12 pilot report", T / "wp12", ["after_wp11b.py", "--report-only"], ["PILOT.md", "pilot.json"], ["runs"]),
    ("H9 load test score", R / "registration", ["load_score.py"], ["load/SCORE.md"], ["load/runs.csv.gz"]),
    ("H10 exploration", R / "registration", ["memory_score.py", "--explored", "memory/explored"],
     ["memory/explored/EXPLORED.md"], ["memory/explored/runs.csv.gz"]),
    ("H10 memory score", R / "registration", ["memory_score.py"], ["memory/SCORE.md"], ["memory/runs.csv.gz"]),
    ("H10's check, every request followed by itself", R / "registration",
     ["request_check.py", "score", "--runs", "requests", "--out", "requests/SCORE.md"], ["requests/SCORE.md"],
     ["requests/runs.csv.gz"]),
    ("H12's tuning, round by round", R / "registration", ["queue_effort.py"], ["queue/TUNING.md"], []),
    ("H12 exploration", R / "registration", ["queue_score.py", "--explored", "queue/explored"],
     ["queue/explored/EXPLORED.md"], ["queue/explored/runs.csv.gz"]),
    ("H12 queue score", R / "registration", ["queue_score.py"], ["queue/SCORE.md"], ["queue/runs.csv.gz"]),
    ("WP14, counted a second time", R / "registration",
     ["wp14_recount.py", "--results", "confirmatory", "--out", "CONFIRMATORY_RECOUNT.md"], ["CONFIRMATORY_RECOUNT.md"],
     ["confirmatory/SHA256SUMS"]),
    ("cost of a refused request", T / "measure", ["refusal_cost.py", "--out", "refusal_cost", "--report-only"],
     ["refusal_cost/REFUSAL_COST.md"], ["refusal_cost/blocks.json"]),
    ("WP11c parameters", T / "validation", ["queue_fit.py", "--calibration", "calibration_v3"],
     ["calibration_v3/parameters.json", "calibration_v3/CALIBRATION.md"], ["calibration_v3/requests.csv.gz"]),
    ("WP11c on the known cells (a simulation)", T / "validation",
     ["known_cells.py", "--parameters", "november_parameters.json", "--out", "KNOWN_CELLS_V3.md"],
     ["KNOWN_CELLS_V3.md"], [VECTORS]),
    ("WP11c rehearsals", T / "validation", ["rehearsal_report.py"], ["rehearsal_v3/REHEARSAL.md"],
     ["rehearsal_v3/first/runs"]),
    ("WP11c rehearsals, the law that lost (a simulation)", T / "validation", ["rehearsal_crowd.py"],
     ["rehearsal_v3/REHEARSAL_CROWD.md"], [VECTORS]),
    ("WP11c predictions (a simulation)", T / "validation",
     ["predict_queue.py", "--parameters", "calibration_v3/parameters.json", "--cells", "cells_v3.json", "--inputs",
      "inputs_v3", "--tokens", "prompt_tokens_v3.csv.gz", "--out", "predictions_v3.json"], ["predictions_v3.json"],
     [VECTORS]),
    ("WP11c score", T / "validation",
     ["score_queue.py", "--runs", "runs_v3", "--cells", "cells_v3.json", "--predictions", "predictions_v3.json",
      "--old", "predictions_v3_wp11b.json", "--calibration", "calibration_v3", "--after", "calibration_v3_after",
      "--report", "VALIDATION_V3.md", "--plot", "validation_v3_bland_altman.png"], ["VALIDATION_V3.md"],
     ["runs_v3/actuator.jsonl"]),
    ("WP11c, counted a second time", T / "validation_recount",
     ["cells_recount.py", "wp11c", "--runs", "../validation/runs_v3", "--cells", "../validation/cells_v3.json",
      "--predictions", "../validation/predictions_v3.json", "--old", "../validation/predictions_v3_wp11b.json",
      "--report", "../validation/VALIDATION_V3.md", "--out", "WP11C.md"], ["WP11C.md"],
     ["../validation/runs_v3/actuator.jsonl"]),
    ("WP11c rejected runs (described after the score)", T / "validation",
     ["rejected_runs.py", "--runs", "runs_v3", "--predictions", "predictions_v3.json", "--out", "REJECTED_V3.md"],
     ["REJECTED_V3.md"], ["runs_v3/actuator.jsonl"]),
    ("WP11c predictions of WP11b's model", T / "validation",
     ["predict_old.py", "--parameters", "calibration_v3/parameters.json", "--cells", "cells_v3.json", "--inputs",
      "inputs_v3", "--out", "predictions_v3_wp11b.json"], ["predictions_v3_wp11b.json"], [VECTORS]),
    ("WP11c's model on WP12's runs, whose planners moved the pods", T / "validation",
     ["moving_runs.py", "report", "--predictions", "moving_runs.json", "--out", "MOVING_RUNS.md"], ["MOVING_RUNS.md"],
     []),
    ("GPU probe of the server's settings", T / "gpu", ["probe_table.py"], ["probe/PROBE.md"], []),
    ("GPU rehearsal and the test's loads (a simulation)", T / "gpu",
     ["gpu_rehearsal.py", "--out", "rehearsal/REHEARSAL.md"], ["rehearsal/REHEARSAL.md"], []),
    ("GPU rehearsal, counted a second time", T / "validation_recount",
     ["cells_recount.py", "gpu", "--runs", "../gpu/rehearsal", "--cells", "../gpu/rehearsal/ran.json", "--report",
      "../gpu/rehearsal/REHEARSAL.md", "--out", "GPU_REHEARSAL.md"], ["GPU_REHEARSAL.md"], []),
    ("GPU test", T / "gpu",
     ["gpu_score.py", "--design", "cells.json", "--runs", "runs", "--report", "GPU_VALIDATION.md"],
     ["GPU_VALIDATION.md"], []),
    ("GPU test, counted a second time", T / "validation_recount",
     ["cells_recount.py", "gpu", "--runs", "../gpu/runs", "--cells", "../gpu/cells.json", "--report",
      "../gpu/GPU_VALIDATION.md", "--out", "GPU.md"], ["GPU.md"], []),
    ("the plants of H10 and H12 on the GPU test's cells (after its score)", T / "validation_recount",
     ["plants_on_cards.py", "--runs", "../gpu/runs", "--cells", "../gpu/cells.json", "--out", "PLANTS.md"],
     ["PLANTS.md"], []),
    ("first hosted pilot beside both twins (a simulation)", T / "h11", ["first_pilot.py", "--out", "FIRST_PILOT.md"],
     ["FIRST_PILOT.md"], []),
    ("H11's pilot", T / "h11",
     ["h11_score.py", "score", "--plan", "pilot_plan.json", "--runs", "pilot/runs", "--expected", "pilot/expected.csv",
      "--title", "The pilot of H11", "--out", "pilot/PILOT.md"], ["pilot/PILOT.md"], []),
    ("H11's pilot, counted a second time", T / "h11_recount",
     ["recount.py", "--plan", "../h11/pilot_plan.json", "--runs", "../h11/pilot/runs", "--expected",
      "../h11/pilot/expected.csv", "--report", "../h11/pilot/PILOT.md", "--title", "H11's pilot", "--out",
      "RECOUNT_PILOT.md"], ["RECOUNT_PILOT.md"], []),
    ("H11's sample size (a simulation)", T / "h11",
     ["h11_power.py", "--made", "power", "--pilot", "pilot", "--plan", "pilot_plan.json", "--out", "power/POWER.md"],
     ["power/POWER.md"], []),
    ("H11", T / "h11",
     ["h11_score.py", "score", "--plan", "main_plan.json", "--runs", "main/runs", "--expected", "main_expected.csv",
      "--title", "H11", "--out", "main/H11.md"], ["main/H11.md"], []),
    ("H11, counted a second time", T / "h11_recount",
     ["recount.py", "--plan", "../h11/main_plan.json", "--runs", "../h11/main/runs", "--expected",
      "../h11/main_expected.csv", "--report", "../h11/main/H11.md", "--title", "H11", "--out", "RECOUNT.md"],
     ["RECOUNT.md"], []),
    ("H11: how often the sight of the waiting requests changed a decision", T / "h11_recount",
     ["sight.py", "--plan", "../h11/main_plan.json", "--runs", "../h11/main/runs", "--out", "SIGHT.md"],
     ["SIGHT.md"], []),
    ("H11's planner with a forecast (a simulation)", T / "h11_foresight",
     ["foresight.py", "compare", "--plan", "../h11/main_plan.json", "--expected", "../h11/main_expected.csv", "--out",
      "FORESIGHT.md"], ["FORESIGHT.md"], []),
    ("H11's planner with foresight beside plans that a search found (a simulation)", T / "h11_foresight",
     ["foresight_search.py", "report", "--rows", "search.csv", "--expected", "../h11/main_expected.csv", "--out",
      "SEARCH.md"], ["SEARCH.md"], []),
]


def run(step, strict: bool = False) -> tuple[str, str]:
    name, cwd, cmd, reports, needs = step
    missing = [n for n in needs if not (cwd / n).exists()]
    if missing:
        return "skipped", f"needs {', '.join(missing)}"
    paths = [(cwd / r).relative_to(REPO).as_posix() for r in reports]
    tracked = subprocess.run(["git", "ls-files", "--", *paths], cwd=REPO, capture_output=True, text=True)
    if tracked.returncode != 0:
        return "failed", f"git ls-files: {first_line(tracked)}"
    untracked = sorted(set(paths) - set(tracked.stdout.splitlines()))
    if untracked:   # git diff ignores an untracked file: it would read as identical
        return "failed", f"not tracked by git, so nothing to compare with: {', '.join(untracked)}"
    t0 = time.time()
    # A report printed on Windows' console encoding would stop at its first minus sign
    proc = subprocess.run([sys.executable, *cmd], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    if proc.returncode != 0:
        return "failed", proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else f"exit {proc.returncode}"
    stat = subprocess.run(["git", "diff", "--ignore-cr-at-eol", "--stat", "--", *paths], cwd=REPO,
                          capture_output=True, text=True)
    if stat.returncode != 0:   # an error prints nothing on stdout: never read that as identical
        return "failed", f"git diff: {first_line(stat)}"
    diff = stat.stdout.strip()
    if not diff:
        return "identical", f"{time.time() - t0:.0f} s"
    changed = subprocess.run(["git", "diff", "--ignore-cr-at-eol", "--name-only", "--", *paths], cwd=REPO,
                             capture_output=True, text=True).stdout.split()
    worst = [numbers_only(rel, REPO) for rel in changed]
    if not strict and changed and all(w is not None and w <= TOLERANCE for w in worst):
        return "numeric", f"numbers only, largest relative difference {max(worst):.1e} ({diff.splitlines()[-1]})"
    return "drift", diff.splitlines()[-1]


def first_line(proc: subprocess.CompletedProcess) -> str:
    text = (proc.stderr or "").strip()
    return text.splitlines()[0] if text else f"exit {proc.returncode}"


def in_checkout(repo: Path) -> bool:
    """Whether repo is the top of a git work tree (not a plain folder, nor one inside another repository)."""
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=repo, capture_output=True, text=True)
    if top.returncode != 0:
        return False
    return os.path.normcase(Path(top.stdout.strip()).resolve()) == os.path.normcase(repo.resolve())


def numbers_only(rel: str, repo: Path = REPO) -> float | None:
    """The largest relative difference between the committed and the rebuilt
    file when they differ in numbers only, else None (text or binary drift)."""
    old = subprocess.run(["git", "show", f"HEAD:{rel}"], cwd=repo, capture_output=True).stdout
    new = (repo / rel).read_bytes()
    if b"\0" in old or b"\0" in new:
        return None
    old, new = old.replace(b"\r\n", b"\n"), new.replace(b"\r\n", b"\n")
    if NUMBER.sub(b"#", old) != NUMBER.sub(b"#", new):
        return None
    worst = 0.0
    for a, b in zip(NUMBER.findall(old), NUMBER.findall(new)):
        if a != b:
            x, y = float(a), float(b)
            scale = max(abs(x), abs(y))
            worst = max(worst, abs(x - y) / scale if scale else 0.0)
    return worst


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--strict", action="store_true", help="numbers must match byte for byte too")
    args = ap.parse_args(argv)
    if args.list:
        for name, cwd, cmd, reports, _ in STEPS:
            print(f"{name}: (cd {cwd.relative_to(REPO)} && python {' '.join(cmd)}) -> {', '.join(reports)}")
        return 0
    if not in_checkout(REPO):
        print(NOT_A_CHECKOUT, file=sys.stderr)
        return 2
    bad = numeric = 0
    for step in STEPS:
        status, note = run(step, args.strict)
        bad += status in ("drift", "failed")
        numeric += status == "numeric"
        print(f"{status:9s} {step[0]}: {note}", flush=True)
    tail = f" ({numeric} step(s) differ in the last digits of numbers only, within {TOLERANCE:g})" if numeric else ""
    print(("programme 2 reproduces" if not bad else f"{bad} step(s) drifted or failed") + tail)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
