"""FORECAST_TRACE.md from the code alone: write its synthetic trace, then run forecast_trace.py on it.

The record's trace is the BurstGPT stand-in of `research/traces/etl_burstgpt.py
--synthetic --seed 42`. Git does not carry it (`research/traces/out/` is
ignored), so scripts/reproduce.py runs the record through this file. The trace
is written as CSV even where pyarrow would make the ETL choose parquet, because
the record names the CSV.

    python forecast_trace_standin.py
"""

from __future__ import annotations

import gzip
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "traces"))

import etl_burstgpt  # noqa: E402
import forecast_trace  # noqa: E402

SEED = 42
TRACE_NAME = "burstgpt_synth.csv.gz"


def write_standin(folder: Path) -> Path:
    """The seeded stand-in in `folder`, in the ETL's CSV form."""
    frame = etl_burstgpt.normalize(etl_burstgpt.synthetic_raw(SEED), SEED)
    path = folder / TRACE_NAME
    with gzip.open(path, "wt", newline="", encoding="utf-8") as fh:
        frame.to_csv(fh, index=False)
    return path


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        sys.argv = ["forecast_trace.py", "--trace", str(write_standin(Path(folder)))]
        forecast_trace.main()


if __name__ == "__main__":
    main()
