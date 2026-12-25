"""The seeds of a small registered campaign: the round T0 names, one draw, and what a loaded draw must satisfy."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seeds  # noqa: E402
import small_draw  # noqa: E402
from test_seeds import GENESIS, INFO, PERIOD, ROUND_1000  # noqa: E402

DUE = seeds.round_time(1000, GENESIS, PERIOD)
T0 = seeds.utc(DUE - small_draw.DELAY_S)            # the push whose round is 1000
COMMIT = "a" * 40


def fetch(url: str) -> dict:
    return INFO if url.endswith("/info") else {**ROUND_1000, "round": int(url.rsplit("/", 1)[1])}


@pytest.fixture
def protocol(tmp_path: Path) -> Path:
    path = tmp_path / "PREREG_X.md"
    path.write_bytes(b"# what will be tested\n")
    return path


def test_t0_names_the_first_round_due_half_an_hour_later():
    assert small_draw.DELAY_S == 1800
    assert small_draw.named_round(T0, fetch) == 1000
    assert small_draw.named_round(seeds.utc(DUE - small_draw.DELAY_S + 1), fetch) == 1001


def test_a_draw_holds_what_its_check_needs(protocol, tmp_path):
    made = small_draw.make(protocol, T0, COMMIT, tmp_path / "draw.json", fetch, now=DUE + 60)
    assert made["round"] == 1000 and made["t0"] == T0 and made["commit"] == COMMIT
    assert made["master_seed"] == seeds.master_seed(seeds.file_digest(protocol), ROUND_1000["randomness"])
    assert small_draw.load(protocol, tmp_path / "draw.json") == made


def test_nothing_is_drawn_early_twice_or_from_a_file_with_windows_line_ends(protocol, tmp_path):
    out = tmp_path / "draw.json"
    with pytest.raises(seeds.NotYet):
        small_draw.make(protocol, T0, COMMIT, out, fetch, now=DUE - 1)
    assert not out.exists()
    small_draw.make(protocol, T0, COMMIT, out, fetch, now=DUE)
    with pytest.raises(small_draw.Refused, match="made once"):
        small_draw.make(protocol, T0, COMMIT, out, fetch, now=DUE)
    protocol.write_bytes(b"# what will be tested\r\n")
    with pytest.raises(small_draw.Refused, match="line ends"):
        small_draw.make(protocol, T0, COMMIT, tmp_path / "other.json", fetch, now=DUE)


@pytest.mark.parametrize("change, message", [
    ({"master_seed": "00" * 32}, "does not follow"), ({"randomness": "00" * 32}, "SHA-256 of its signature"),
    ({"t0": "2023-08-23T15:30:00Z"}, "names round"), ({"protocol_sha256": "11" * 32}, "another protocol")])
def test_a_changed_draw_is_refused(protocol, tmp_path, change, message):
    path = tmp_path / "draw.json"
    made = small_draw.make(protocol, T0, COMMIT, path, fetch, now=DUE)
    path.write_text(json.dumps({**made, **change}), encoding="utf-8")
    with pytest.raises((small_draw.Refused, seeds.DrawError), match=message):
        small_draw.load(protocol, path)


def test_a_run_seed_follows_from_the_master_seed_and_the_runs_name():
    master = "ab" * 32
    assert small_draw.seed_of(master, "x|1") == seeds.run_seed(master, "x|1") % (2**31 - 1)
    assert small_draw.seed_of(master, "x|1") != small_draw.seed_of(master, "x|2")
