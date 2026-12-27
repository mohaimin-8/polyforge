"""One session of the GPU test: a rented machine calibrates itself, predicts its cells, then runs them (programme 2,
WP19 step 2).

These cards hold their clock down to stay within 70 W, no two run alike, and a rented machine is another one every
time. So a session does everything on the cards it has got. For each model, in the design's order for this session:

  1  start its servers, warm them up, and run the loops of every pool (gpu_load.loops)
  2  fit the law of every pool to them                                  -> loops.json, parameters.json
  3  make the schedules of the model's cells for these pools            -> inputs/
  4  predict every cell, and print the SHA-256 of what was predicted    -> predictions.json
  5  run the cells, each once, printing no latency                      -> cellNN.csv.gz
  6  run both ends of the scale again                                   -> after.json

Steps 2 to 4 take nothing but the loops, the design and the data set. They can be done again from the record, and
gpu_score.py does. The design (cells.json) is drawn by gpu_cells.py; the notebook's log holds the time of every line.

    python gpu_session.py --design cells.json --session 0 --out OUT
    python gpu_session.py --design rehearsal/cells.json --session 0 --only 3 7 11 --out OUT
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Mapping, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import gpu_cells  # noqa: E402
import gpu_fit  # noqa: E402
import gpu_load  # noqa: E402
import gpu_predict  # noqa: E402

PICKS = 2                    # the client's picks have a seed of their own beside the schedules'


def prepare(design: Mapping, cells: Sequence[Mapping], days: Mapping, folder: Path, lengths: gpu_fit.Lengths,
            replications: int = gpu_predict.REPLICATIONS) -> dict:
    """Steps 2 to 4, from the loops in the folder: the law, the schedules and the predictions of a model's cells."""
    parameters = gpu_fit.fit(folder, lengths, gpu_load.SLOTS)
    gpu_load.write_json(folder / "parameters.json", parameters)
    said = gpu_cells.write_schedules(design, cells, parameters["pools"], len(lengths), days, folder)
    predicted = gpu_predict.predict_cells(cells, folder, parameters, lengths, design["slo_s"],
                                          replications=replications)
    doc = {name: {**said[name], **p} for name, p in predicted.items()}
    gpu_load.write_json(folder / "predictions.json", doc)
    return doc


def run_model(tier: str, order: Sequence[int], design: Mapping, session: int, days: Mapping, out: Path,
              prompts: Sequence[gpu_load.Prompt]) -> dict:
    folder, by_number = out / tier, {c["cell"]: c for c in design["cells"]}
    cells, model = [by_number[n] for n in order], gpu_load.MODELS[tier]
    folder.mkdir()
    with gpu_load.Servers(tier, folder) as servers:
        gpu_load.measure_loops(servers, gpu_load.loops(model), prompts, "loops.json")
        prepare(design, cells, days, folder, gpu_fit.read_lengths(out / "lengths.csv.gz"))
        digest = hashlib.sha256((folder / "predictions.json").read_bytes()).hexdigest()
        print(f"{tier}: {len(cells)} cells predicted, sha256 {digest}", flush=True)
        done = gpu_load.run_cells(servers, cells, prompts, design["schedule_seed"] + PICKS + session)
        gpu_load.measure_loops(servers, gpu_load.loops_after(model), prompts, "after.json")
    return {"predictions_sha256": digest, "cells": done}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--design", type=Path, required=True, help="gpu_cells.py's cells")
    ap.add_argument("--session", type=int, required=True)
    ap.add_argument("--only", type=int, nargs="+", help="a rehearsal: only these cells")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    design = json.loads(args.design.read_text(encoding="utf-8"))
    if args.only and not design["rehearsal"]:
        ap.error("a registered session runs every cell")
    days, _ = gpu_cells.streams()
    with gpu_load.recorded(args.out, "session") as (prompts, record):
        for tier, order in design["sessions"][args.session]:
            record[tier] = run_model(tier, [n for n in order if not args.only or n in args.only], design,
                                     args.session, days, args.out, prompts)
    return 0


if __name__ == "__main__":
    sys.exit(main())
