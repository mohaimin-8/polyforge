"""The headroom report counts the registered static arm's runs below the hindsight static, and says why."""

from pathlib import Path

import pandas as pd

import headroom_pilot as wp1

HERE = Path(__file__).resolve().parent


def _arm(beats: list[bool], workload: list[str], size: list[str], j: list[float], static: list[float]) -> pd.DataFrame:
    return pd.DataFrame({"system": wp1.STATIC_ARM, "beats_static": beats, "workload": workload,
                         "cluster_size": size, "J_L": j, "static": static})


def test_the_static_arm_below_the_static_reference_is_counted_and_explained():
    """The reference picks each tenant's state on its own terms and never optimises the fairness
    term, so the equal-share static arm beat it in 5 of 300 LEVEL2 worlds (agentic, small cluster)
    by up to 0.0023; the arms table showed that as '2%' with nothing to say how a static arm can
    beat the hindsight static."""
    worlds = pd.read_csv(HERE / "data" / "headroom_worlds.csv.gz", float_precision="round_trip")
    line = next(x for x in wp1.report(worlds).splitlines() if x.startswith("- Registered static arm"))
    assert "below the hindsight static: 5 of 300 (agentic; small; by at most 0.0023): " in line
    assert "fairness term" in line
    assert line in (HERE / "HEADROOM_PILOT.md").read_text(encoding="utf-8").splitlines()


def test_the_line_names_every_class_and_size_and_the_largest_margin():
    df = _arm([True, False, True], ["b", "a", "a"], ["small", "large", "large"],
              [1.0, 2.0, 0.5], [1.001, 1.0, 0.503])
    line = wp1._static_line(df)
    assert ": 2 of 3 (a, b; large, small; by at most 0.0030): " in line


def test_a_static_arm_never_below_the_reference_gives_a_bare_count():
    df = _arm([False, False], ["a", "a"], ["small", "small"], [1.0, 1.0], [0.9, 0.9])
    assert wp1._static_line(df).endswith("below the hindsight static: 0 of 2.")
