"""The seven arms: the same thing in the twin and in the cluster."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
for p in (HERE.parent / "hvpa" / "planner", HERE / "planner", HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import seven_arms as sa  # noqa: E402
import planner_h11  # noqa: E402

PLANT = sa.queue_twin.service_plant.from_calibration(HERE.parent / "hvpa_hosted" / "calibration" / "calibration.json")
EXAMPLE = {**dict.fromkeys(sa.PLANNERS, (1.25,)), **dict.fromkeys(("keda", "keda_vpa"), (0.5, 0.8, 60.0)),
           "fixed": (3, 0.5)}


def by_kind(arm: str) -> dict[str, dict]:
    return {o["kind"]: o for o in sa.objects(arm, EXAMPLE[arm], PLANT)}


def container(arm: str) -> dict:
    return by_kind(arm)["Deployment"]["spec"]["template"]["spec"]["containers"][0]


def test_every_arm_has_a_label_settings_to_choose_from_and_a_twin():
    assert set(sa.LABELS) == set(sa.ARMS) and len(sa.ARMS) == 7
    for arm in sa.ARMS:
        choices = sa.candidates(arm, PLANT)
        assert len(set(choices)) == len(choices) >= 10
        assert json.loads(json.dumps(choices)) == [list(c) for c in choices]
        sa.in_twin(arm, choices[0], PLANT)


def test_both_keda_arms_choose_from_the_same_settings():
    assert sa.candidates("keda", PLANT) == sa.candidates("keda_vpa", PLANT)


def test_the_fixed_plans_are_all_that_the_node_holds():
    plans = sa.candidates("fixed", PLANT)
    assert all(r * c <= PLANT.node_cpu for r, c in plans) and {(8, 0.25), (6, 0.5), (3, 1.0), (1, 2.0)} <= set(plans)


@pytest.mark.parametrize("arm", sa.ARMS)
def test_the_cluster_starts_where_the_twin_starts(arm):
    cl = sa.queue_twin.twin.Cluster(node_cpu=PLANT.node_cpu)
    sa.in_twin(arm, EXAMPLE[arm], PLANT).start(cl)
    pods, cores = sa.first(arm, EXAMPLE[arm])
    assert (len(cl.pods), {p.cpu for p in cl.pods}) == (pods, {cores})


@pytest.mark.parametrize("arm", sa.PLANNERS)
def test_a_planners_pod_gets_the_twins_settings(arm):
    command = container(arm)["command"]
    program = command[command.index("/m/planner_h11.py") + 1:]
    live, twin = planner_h11.settings(planner_h11.arguments(program)), sa.in_twin(arm, EXAMPLE[arm], PLANT)
    assert (live.way, live.remembers, live.width, live.headroom, live.kappa) == (
        twin.way, twin.remembers, twin.width, twin.headroom, twin.kappa)
    assert live.kappa == sa.KAPPA and set(by_kind(arm)) == {"ServiceAccount", "Role", "RoleBinding", "Deployment"}


@pytest.mark.parametrize("arm", ["keda", "keda_vpa", "fixed"])
def test_an_arm_without_a_planner_keeps_a_pod_of_the_same_size_that_does_nothing(arm):
    assert container(arm)["command"] == ["sleep", "infinity"]
    assert container(arm)["resources"] == container("joint")["resources"]
    assert ("VerticalPodAutoscaler" in by_kind(arm)) is (arm == "keda_vpa")


def test_kedas_object_has_the_twins_target_and_window():
    keda, twin = by_kind("keda")["ScaledObject"]["spec"], sa.in_twin("keda", EXAMPLE["keda"], PLANT)
    assert float(keda["triggers"][0]["metadata"]["threshold"]) == pytest.approx(twin.target_rps, rel=1e-5)
    assert keda["advanced"]["horizontalPodAutoscalerConfig"]["behavior"] == {
        "scaleDown": {"stabilizationWindowSeconds": 60}}
    assert by_kind("keda_vpa")["ScaledObject"] == by_kind("keda")["ScaledObject"]


def test_no_pod_of_a_planner_lives_on_when_it_is_deleted():
    for arm in sa.ARMS:
        assert by_kind(arm)["Deployment"]["spec"]["template"]["spec"]["terminationGracePeriodSeconds"] == 1


def test_in_the_orders_every_arm_takes_every_place_and_follows_every_other_equally_often():
    n = len(sa.ARMS)
    assert len(sa.ORDERS) == 2 * n and all(sorted(row) == sorted(sa.ARMS) for row in sa.ORDERS)
    assert set(Counter((place, arm) for row in sa.ORDERS for place, arm in enumerate(row)).values()) == {2}
    assert set(Counter(pair for row in sa.ORDERS for pair in zip(row, row[1:])).values()) == {2}


def test_an_unknown_arm_is_refused():
    for ask in (sa.candidates, lambda arm, plant: sa.in_twin(arm, (1.0,), plant),
                lambda arm, plant: sa.objects(arm, (1.0,), plant)):
        with pytest.raises(KeyError, match="A1"):
            ask("A1", PLANT)
