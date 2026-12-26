"""The simulator's step model, in the form that WP11b tested, on WP11c's cells: described, no target.

WP11b's calibration of a tier has two parts (predict.py): the shape of its latency under load (exponent, tail) and its
level (L0, the capacity of every pool size). The level belongs to the speed of the host. The shape stays November's;
L0 is multiplied by how much longer the same single requests take now (november.slower), and the capacities are those
that WP11c's calibration measured. Everything else is predict.py's own code.

    python predict_old.py --parameters calibration_v3/parameters.json --cells cells_v3.json --inputs inputs_v3 \
        --out predictions_v3_wp11b.json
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
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import cell_hits  # noqa: E402
import cell_schedules as cs  # noqa: E402
import november  # noqa: E402
import predict  # noqa: E402

PRICE_CORE_HR = 0.526 / 4    # predict.py's default


def levelled(fitted: Mapping, levels: Path) -> dict[str, dict]:
    """WP11b's calibration of both tiers at the speed of `fitted`, a queue_fit.py calibration in folder `levels`."""
    slower = november.slower(fitted)
    out = {}
    for tier in ("small", "mid"):
        shape = predict.calibrate(november.CALIBRATION / f"{tier}_r1")
        out[tier] = {**shape, "l0_s": shape["l0_s"] * slower[tier], "slower_than_november": slower[tier],
                     "capacity_per_replica_rps": predict.measured_capacity(levels, tier, 1),
                     "replica_scaling_exponent": predict.fitted_scaling(levels, tier)}
    return out


def predict_cell(cell: Mapping, table: Sequence[Mapping], cal: Mapping, slo_ms: float, cached: tuple) -> dict:
    demand = predict.demand_from_table(table)
    knob = {t: cs.CACHE_KNOB_MB[cell["cache"]] for t in cs.TENANTS}
    delays = predict.miss_latency_s(cell, demand, cs.PINS, cal)
    replay = cell_hits.replay_cell(table, *cached, knob, lambda t, s: delays[(t, s)])
    hits = cell_hits.hits_per_step(table, replay.hits, cs.STEPS)
    out = predict.predict_cell(cell, demand, cs.PINS, hits, cal, PRICE_CORE_HR)
    if abs(out["slo_ms"] - slo_ms) > 0.01:
        raise ValueError(f"the step model's target is {out['slo_ms']} ms, the queue model's {slo_ms} ms")
    return {**out, "slo_ms": slo_ms}


def predict_all(parameters: Path, cells: Path, inputs: Path) -> dict:
    fitted = json.loads(parameters.read_text(encoding="utf-8"))
    cal, slo_ms = levelled(fitted, parameters.parent), november.slo_ms(fitted)
    meta = cs.wp6_meta_path()
    known = pd.read_parquet(meta, columns=["doc", "key_bytes"])
    cached = (np.load(str(meta).replace(".meta.parquet", ".f32.npy"), mmap_mode="r"), known["doc"].tolist(),
              known["key_bytes"].to_numpy())
    design = json.loads(cells.read_text(encoding="utf-8"))["cells"]
    predictions = [predict_cell(c, cs.read_table(inputs / f"cell{c['cell']:02d}.csv.gz"), cal, slo_ms, cached)
                   for c in design]
    return {"rules": {"form": "the simulator's step model as WP11b tested it, its level measured again",
                      "slo_ms": slo_ms, "price_core_hr": PRICE_CORE_HR, "replica_scaling": "fitted"},
            "calibration": cal, "predictions": predictions}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--parameters", type=Path, required=True)
    ap.add_argument("--cells", type=Path, required=True)
    ap.add_argument("--inputs", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    out = predict_all(args.parameters, args.cells, args.inputs)
    args.out.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(out['predictions'])} cells by the step model, target {out['rules']['slo_ms']} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
