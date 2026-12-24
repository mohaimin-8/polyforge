"""The operator chart's readme against the chart itself.

A reader installs from this page. Until 2026-12-24 it named version 1.0.0, which
the changelog calls superseded (known advisories, image tags that do not exist),
and said that the planner's API had no authentication, although the chart has
shipped a bearer token, on by default, since session 43.

Run: python -m pytest scripts/test_chart_readme.py -q
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

CHART = Path(__file__).resolve().parents[1] / "deploy" / "helm" / "polyforge-operator"
README = (CHART / "README.md").read_text(encoding="utf-8")
VALUES = yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))
RELEASE = yaml.safe_load((CHART / "Chart.yaml").read_text(encoding="utf-8"))["appVersion"]
# "| `planner.enabled` | `true` | ...": one key, one default, both in backticks.
ROWS = re.findall(r"^\| `([A-Za-z.]+)` \| `([^`]*)` \|", README, re.MULTILINE)


def default_of(key: str) -> object:
    value = VALUES
    for part in key.split("."):
        value = value[part]
    return value


def test_the_readme_installs_the_current_release() -> None:
    named = re.findall(r"--version (\S+)", README)
    assert named, "the readme no longer shows an install from the registry"
    assert set(named) == {RELEASE.removeprefix("v")}


@pytest.mark.parametrize(("key", "shown"), ROWS)
def test_a_default_in_the_table_is_the_charts_default(key: str, shown: str) -> None:
    assert yaml.safe_load(shown) == default_of(key)


def test_the_readme_describes_the_planners_token() -> None:
    assert default_of("planner.auth.enabled") is True
    assert "planner.auth.enabled" in dict(ROWS)
    for name in ("README.md", "values.yaml", "templates/networkpolicy.yaml"):
        text = (CHART / name).read_text(encoding="utf-8")
        assert "unauthenticated by design" not in text and "plain unauthenticated HTTP" not in text, name
