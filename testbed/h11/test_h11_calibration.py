"""The calibration that H11 stands on is what its kept curves give."""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parents[1] / "research" / "hvpa"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import calibration  # noqa: E402
import h11_plan  # noqa: E402


def unpacked(source: Path, to: Path) -> Path:
    for f in (f for f in source.rglob("*") if f.is_file()):
        target = to / f.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        if f.suffix == ".gz":
            target.with_suffix("").write_bytes(gzip.decompress(f.read_bytes()))
        else:
            target.write_bytes(f.read_bytes())
    return to


def test_the_kept_curves_give_the_calibration(tmp_path):
    curves, out = unpacked(h11_plan.CALIBRATION, tmp_path / "curves"), tmp_path / "again.json"
    assert calibration.main(["--curves", str(curves), "--node-cpu-file", str(curves / "node_cpu.json"),
                             "--out", str(out)]) == 0
    kept, again = (json.loads(f.read_text(encoding="utf-8")) for f in (h11_plan.CALIBRATION / "calibration.json", out))
    assert set(kept) == set(again)
    for name in ("cpu_per_request_s", "congestion_exponent", "tail_f0", "tail_b", "slo_s", "node_cpu"):
        assert again[name] == pytest.approx(kept[name], rel=1e-6), name


def test_it_was_measured_on_the_kind_of_machine_that_the_runs_ask_for():
    facts = json.loads((h11_plan.CALIBRATION / "machine.json").read_text(encoding="utf-8"))
    assert facts["processor"]["Model name"] == "Neoverse-N2" and facts["processor"]["CPU(s)"] == "4"
    assert h11_plan.PLANT.cpu_per_request_s == pytest.approx(0.0404, abs=5e-5)
