"""serving_curves.py: engine modes never pooled, failures kept, the report current."""

from __future__ import annotations

import pytest

import serving_curves as sc


def row(tier: str, eager: bool, c: int, wall: float, version: str = "v1", error: str = "") -> dict:
    return {"tier": tier, "model": f"Qwen/{tier}", "tensor_parallel": "1", "enforce_eager": str(eager),
            "concurrency": str(c), "rep": "0", "wall_s": "" if error else str(wall),
            "rps": "" if error else str(c / wall), "tokens_per_s": "" if error else str(48 * c / wall),
            "error": error, "version": version}


def test_modes_are_never_pooled():
    # Arrange: the same tier and level measured compiled (fast) and eager (slow)
    rows = [row("small", False, 1, 0.7), row("small", True, 1, 1.2, "v2")]

    # Act
    stats, _ = sc.summarise(rows)

    # Assert: two cells, each with its own median, and no 0.95 s average anywhere
    assert stats[("small", "compiled", 1)]["wall"] == 0.7
    assert stats[("small", "eager", 1)]["wall"] == 1.2


def test_a_failure_keeps_the_levels_before_it():
    stats, errors = sc.summarise([row("mid", False, 1, 1.6), row("mid", False, 256, 0, error="EngineDeadError: x")])

    assert list(stats) == [("mid", "compiled", 1)]
    assert [e["concurrency"] for e in errors] == ["256"]


def test_failure_lines_name_the_cause_only_where_a_log_exists():
    errors = [row("mid", False, 256, 0, "v1", "EngineDeadError: x"), row("small", True, 2, 0, "v2", "EngineDeadError: x")]

    known, unknown = sc.failure_lines(errors, {"v2": "torch.AcceleratorError: CUDA error"})[::-1]

    assert "torch.AcceleratorError: CUDA error" in known
    assert "cause unknown" in unknown


def test_comparison_claims_no_saturation_from_one_level():
    consts = {"replica_capacity_wu": 40.0, "wu_tier_mid": 2.0, "wu_tier_large": 4.0,
              "tier_latency_small": 1000.0, "tier_latency_mid": 2000.0, "tier_latency_large": 3000.0}
    stats, _ = sc.summarise([row("small", False, 1, 0.5), row("mid", False, 1, 1.0), row("mid", False, 64, 8.0)])

    small, mid, large = sc.comparison(stats, consts)[2:]

    assert "no curve" in small and "500 ms / 1000 ms (-50%)" in small
    assert "8.00 at 64 in flight / 20.00" in mid
    assert "not measured" in large


def test_no_data_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="no serving_curves"):
        sc.load(tmp_path)


def test_committed_report_is_what_the_committed_data_gives():
    rows, envs, causes = sc.load()
    stats, errors = sc.summarise(rows)

    text = sc.report(stats, errors, envs, causes, sc.mode_b_constants())

    assert text == sc.OUT.read_text(encoding="utf-8")
    assert "illegal memory access" in text
