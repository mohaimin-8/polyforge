"""The record of the server's probe."""

from __future__ import annotations

import probe_table


def test_the_probes_report_is_what_its_files_give() -> None:
    assert probe_table.report(probe_table.PROBE) == (probe_table.PROBE / "PROBE.md").read_text(encoding="utf-8")
