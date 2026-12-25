"""The dose-response pilot again, refused requests light: same regimes, same seeds, one change."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analysis_exploratory_dose as section  # noqa: E402
import exploratory_dose as reruns  # noqa: E402

REGIME = ["kappa", "width"]


def key(kappa: float, run) -> tuple:
    return (kappa, run.system, run.workload, run.tenant_mix, run.seed)


def test_every_run_of_the_pilot_runs_again_with_one_change():
    pilot = {key(kappa, run): run for kappa, run in reruns.pilot.jobs()}
    again = {key(job.kappa, job.run): job.run for job in reruns.jobs() if job.part == "refused"}
    assert len(again) == 1000 and set(again) == set(pilot)
    for name, run in again.items():
        assert dict(run.model_form) == {**dict(pilot[name].model_form), **dict(reruns.REFUSED_WORK)}


def test_the_gate_runs_every_coupling_and_both_searches_unchanged():
    pilot = {key(kappa, run): run for kappa, run in reruns.pilot.jobs()}
    gate = [job for job in reruns.jobs() if job.part == "unchanged"]
    assert {job.kappa for job in gate} == set(reruns.pilot.KAPPAS)
    assert {job.run.system for job in gate} == {reruns.pilot.arm(reruns.GATE_WIDTH, s) for s in ("joint", "decoupled")}
    assert all(job.run == pilot[key(job.kappa, job.run)] for job in gate)


def test_an_unchanged_run_replays_the_pilot_bit_for_bit():
    wanted = (1.0, reruns.pilot.arm(1, "decoupled"), "ai_cacheable", "uniform")
    kappa, run = next((k, r) for k, r in reruns.pilot.jobs() if key(k, r)[:4] == wanted)
    row = reruns.measure(reruns.Job("unchanged", kappa, run))
    before = section.registered()
    ref = before[(before.kappa == kappa) & (before.width == 1) & (before.search == "decoupled")
                 & (before.workload == run.workload) & (before.tenant_mix == run.tenant_mix)].iloc[0]
    assert "wall_s" not in row                  # a clock reading: equal runs would not give equal files
    assert (row["J"], row["seed"], row["decisions"]) == (ref.J, ref.seed, ref.decisions)


def test_the_registered_gains_are_the_ones_the_pilot_reports():
    text = (reruns.THEORY / "DOSE_RESPONSE_PILOT.md").read_text(encoding="utf-8")
    table = text.split("## Gain by regime", 1)[1].split("\n## ", 1)[0]
    printed = {}
    for line in table.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 6 and re.fullmatch(r"[\d.]+", cells[0]):
            printed.update({(float(cells[0]), w): float(c.split()[0])
                            for w, c in zip(reruns.pilot.WIDTHS, cells[1:], strict=True)})
    ours = section.regimes(section.registered()).set_index(REGIME)
    assert len(printed) == len(ours) == 25
    for regime, gain in printed.items():
        assert ours.gain[regime] == pytest.approx(gain, abs=5.1e-5), regime
    assert section.pilot.spearman(ours["index"], ours.gain) == pytest.approx(0.74, abs=0.005)


def test_a_run_without_its_partner_is_an_error():
    runs = section.registered()
    with pytest.raises(ValueError, match="partner"):
        section.regimes(runs.iloc[1:])
    assert isinstance(section.regimes(runs), pd.DataFrame)
