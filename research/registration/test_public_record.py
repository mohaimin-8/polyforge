"""The public evidence that a protocol came first, checked as a stranger would check it: every time stamp in the
repository holds for the file as it is today, and every random draw starts from the time in its protocol's stamps."""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import timestamps as ts  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("openssl") is None, reason="needs openssl")

V3, GPU, H11 = (Path("testbed") / name for name in ("validation", "gpu", "h11"))
REGISTRATION = Path("research") / "registration"
STAMPS = {                                      # a stamped file -> the folder of its stamps
    REGISTRATION / "PROTOCOL_MEMORY.md": REGISTRATION / "memory_stamps",
    REGISTRATION / "CHECK_REQUESTS.md": REGISTRATION / "requests" / "stamps",
    REGISTRATION / "PROTOCOL_QUEUE.md": REGISTRATION / "queue_stamps",
    GPU / "PROTOCOL_GPU.md": GPU / "stamps",
    **{V3 / name: V3 / "stamps_v3" for name in ("PROTOCOL_V3.md", "predictions_v3.json", "predictions_v3_wp11b.json")},
    **{H11 / name: H11 / "stamps" for name in ("PROTOCOL_H11.md", "main_plan.json", "main_expected.csv")},
}
DRAWS = {                                       # a stamped protocol -> its draw
    REGISTRATION / "PROTOCOL_MEMORY.md": REGISTRATION / "MEMORY_DRAW.json",
    REGISTRATION / "PROTOCOL_QUEUE.md": REGISTRATION / "QUEUE_DRAW.json",
    V3 / "PROTOCOL_V3.md": V3 / "draw_v3.json",
    GPU / "PROTOCOL_GPU.md": GPU / "draw.json",
    H11 / "PROTOCOL_H11.md": H11 / "draw.json",
}


def test_every_stamp_in_the_repository_is_checked_here() -> None:
    found = {p.relative_to(ROOT) for part in ("research", "testbed") for p in (ROOT / part).rglob("*.tsr")
             if "out" not in p.relative_to(ROOT).parts}
    named = {ts.stamp_path(path, folder, who) for path, folder in STAMPS.items() for who in ts.AUTHORITIES}
    assert found == named


@pytest.mark.parametrize("path", STAMPS, ids=lambda p: p.name)
def test_both_stamps_hold_for_the_file_as_it_is_today(path: Path) -> None:
    times = ts.verify(ROOT / path, ROOT / STAMPS[path])
    assert set(times) == set(ts.AUTHORITIES)
    assert max(times.values()) - min(times.values()) < timedelta(minutes=5)


@pytest.mark.parametrize("path", DRAWS, ids=lambda p: p.name)
def test_the_draw_is_of_the_first_round_half_an_hour_after_the_later_stamp(path: Path) -> None:
    if not (ROOT / DRAWS[path]).exists():
        pytest.skip("not drawn yet")
    draw = json.loads((ROOT / DRAWS[path]).read_text(encoding="utf-8"))
    later = max(ts.verify(ROOT / path, ROOT / STAMPS[path]).values())
    assert datetime.fromisoformat(draw["t0"]) == later
    assert draw["protocol_sha256"] == hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
    due = draw["genesis_time"] + (draw["round"] - 1) * draw["period"]
    assert due - draw["period"] < (later + timedelta(minutes=30)).timestamp() <= due
    assert hashlib.sha256(bytes.fromhex(draw["signature"])).hexdigest() == draw["randomness"]
