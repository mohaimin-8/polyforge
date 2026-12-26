"""The hosted machine's setup: which steps it takes, what it leaves out, and the facts it keeps."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import install  # noqa: E402
import machine  # noqa: E402

LSCPU = "Architecture:   aarch64\nCPU(s):  4\nModel name:  Neoverse-N2\nThread(s) per core: 1\nFlags: fp asimd\n"


class Recorder:
    """A runner that notes its commands and lets those that contain `bad` fail."""

    def __init__(self, bad: str = "") -> None:
        self.commands, self.bad = [], bad

    def __call__(self, cmd, stdin=None) -> int:
        self.commands.append(list(cmd))
        return int(bool(self.bad) and self.bad in " ".join(cmd))


@pytest.fixture
def no_download(monkeypatch, tmp_path):
    """install.py with its release files made up here, so that no test needs the network."""
    empty = tmp_path / "docs.yaml"
    empty.write_text("kind: ConfigMap\n", encoding="utf-8")
    monkeypatch.setattr(install, "fetch_verified", lambda name, entry: empty)
    monkeypatch.setattr(install, "OUT", tmp_path)
    monkeypatch.setattr(machine.images, "ARCHIVES", tmp_path / "images")
    monkeypatch.setattr(machine.images, "PLATFORM", machine.images.PLATFORM)


def test_the_cluster_is_the_registered_one_but_for_its_ports_and_the_control_planes_requests():
    here = yaml.safe_load((HERE / "kind.yaml").read_text(encoding="utf-8"))
    then = yaml.safe_load((machine.TESTBED / "kind" / "kind-config.yaml").read_text(encoding="utf-8"))
    assert here["name"] == then["name"] == machine.CONTEXT.removeprefix("kind-")
    assert here["nodes"][0]["image"] == then["nodes"][0]["image"]
    assert (machine.REPO / here["nodes"][0]["extraMounts"][0]["hostPath"]) == HERE / "patches"


def test_every_patch_names_its_own_pods_container():
    patches = sorted((HERE / "patches").iterdir())
    assert len(patches) == 4
    for path in patches:
        container, = yaml.safe_load(path.read_text(encoding="utf-8"))["spec"]["containers"]
        assert container["name"] == path.name.removesuffix("+strategic.yaml") and container["resources"]["requests"]


def test_the_images_are_the_pinned_ones_for_arm(no_download):
    steps = machine.image_steps(machine.wanted_images())
    text = [" ".join(s) for s in steps]
    pulls = [s for s in steps if s[:2] == ["docker", "pull"]]
    assert len(pulls) == 11 and all("@sha256:" in s[-1] and s[3] == "linux/arm64" for s in pulls)
    assert sum("kedacore" in s[-1] for s in pulls) == 3
    assert sum(t.startswith("docker build") for t in text) == 1
    assert sum(t.startswith("kind load") for t in text) == 12


def test_up_makes_the_cluster_first_and_ends_when_both_metrics_apis_answer(no_download):
    run = Recorder()
    machine.up(run)
    text = [" ".join(c) for c in run.commands]
    assert text[0].startswith("kind create cluster")
    assert any(t.startswith("helm") for t in text) and sum(" apply " in t for t in text) == 3
    assert text.index(next(t for t in text if "set resources" in t)) > text.index(next(t for t in text if "helm" in t))
    assert any("-n keda wait --for=condition=available" in t for t in text)
    assert ["apiservice/v1beta1.metrics.k8s.io" in text[-2], "external.metrics" in text[-1]] == [True, True]


@pytest.mark.parametrize("bad", ["kind create", "docker pull", "helm", "set resources"])
def test_a_step_that_fails_ends_the_setup(no_download, bad):
    run = Recorder(bad)
    with pytest.raises(SystemExit, match="stopped with exit code 1"):
        machine.up(run)
    assert bad in " ".join(run.commands[-1])


def test_the_processor_is_named_by_four_lines_of_lscpu():
    assert machine.processor(LSCPU) == {"Architecture": "aarch64", "CPU(s)": "4", "Model name": "Neoverse-N2",
                                        "Thread(s) per core": "1"}


def test_a_machine_is_as_fast_within_the_tolerance_on_both_counts():
    then = {"sha256_mb_s": {"alone": 2058.0, "each_of_3": 2040.0}}
    near = {"sha256_mb_s": {"alone": 1945.0, "each_of_3": 1944.0}}
    crowded = {"sha256_mb_s": {"alone": 2058.0, "each_of_3": 1500.0}}
    assert machine.as_fast(near, then, 0.10) and not machine.as_fast(crowded, then, 0.10)


def test_the_speed_is_a_rate_per_process():
    assert machine.speed(1, seconds=0.2) > 10
