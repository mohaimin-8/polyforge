"""Loops of both models, made by servers whose batches follow a known law."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import gpu_load  # noqa: E402
import made_loops  # noqa: E402


@pytest.fixture(scope="session")
def made(tmp_path_factory) -> Path:
    """A session's folder with its loops and nothing else: lengths.csv.gz, and per model loops.json with its files."""
    out, rng, prompts = tmp_path_factory.mktemp("session"), np.random.default_rng(1), made_loops.prompts()
    gpu_load.write_lengths(out / "lengths.csv.gz", prompts)
    for tier, model in gpu_load.MODELS.items():
        (out / tier).mkdir()
        made_loops.write(out / tier, "loops.json", gpu_load.loops(model), prompts, rng)
        made_loops.write(out / tier, "after.json", gpu_load.loops_after(model), prompts, rng)
    return out
