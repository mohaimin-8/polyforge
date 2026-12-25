"""A run leaves its plant in the simulator's module, and pytest runs every file in one process: put the
published plant back after each test, so that no test depends on which one ran before it."""

from __future__ import annotations

import sys
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def published_plant() -> Iterator[None]:
    yield
    model = sys.modules.get("model")        # research/jcac_sim/model.py, once a test has loaded it
    if model is not None:
        model.set_model_form()
        model.set_economy()
