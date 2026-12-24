"""FORECAST_TRACE.md must rebuild from the code alone.

The gate listed it as needing the raw BurstGPT trace until 2026-12-24. The
record says otherwise: its trace is the ETL's seeded synthetic stand-in, which
git does not carry and this repository's code writes.

Run: python -m pytest research/analysis/test_forecast_trace_standin.py -q
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ANALYSIS_DIR = Path(__file__).resolve().parent


def test_the_committed_record_rebuilds_from_the_code_alone(tmp_path):
    proc = subprocess.run([sys.executable, "forecast_trace_standin.py"], cwd=ANALYSIS_DIR,
                          env={**os.environ, "POLYFORGE_ANALYSIS_OUT": str(tmp_path)},
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    rebuilt = (tmp_path / "FORECAST_TRACE.md").read_text(encoding="utf-8")
    assert rebuilt == (ANALYSIS_DIR / "FORECAST_TRACE.md").read_text(encoding="utf-8")
