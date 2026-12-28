"""Exploration on GitHub: KEDA with pods of a chosen size as a rival, and how much a run's J depends on where the requests go (scratch)"""
import itertools, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, "testbed/hvpa_factorial")
import pandas as pd
import queue_twin as qt

PLANT = qt.service_plant.from_calibration(Path("testbed/hvpa_hosted/calibration/calibration.json"))
SHARES, KAPPA, W = (0.5, 0.6, 0.7), 2e-5, 2
SIGMAS, SHAPES, SEEDS = (0.05, 0.2, 0.4), qt.workloads.all_shapes(), range(300_000, 300_008)
HEADS = (0.7, 0.8, 0.9, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)
TARGETS = (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0, 1.25)
FIXED = [(r, c) for r in range(1, 9) for c in PLANT.cpu_levels if qt.lattice.fits(r, c, PLANT.node_cpu)]
TUNED = {0.05: (0.9, 0.9, 1.5, 0.9, 0.8), 0.2: (1.0, 1.0, 1.75, 1.0, 0.8), 0.4: (1.5, 1.5, 2.0, 1.5, 0.6)}      # joint, joint_memory, knob_memory, order_memory, keda + VPA

def one(case):
    share, sigma, shape, seed = case
    rates, rows = qt.demand(shape, sigma, seed, PLANT, share), []
    def add(arm, found, setting, route=None):
        rows.append((share, sigma, shape, seed, arm, setting, seed if route is None else route, found["J"], found["cost"], found["late"], found["requests"]))
    for r, c in FIXED:
        add("fixed", qt.run(qt.Fixed(r, c), PLANT, rates, seed, KAPPA), f"{r}x{c}")
    for t in TARGETS:
        add("keda_vpa", qt.run(qt.keda_vpa(PLANT, t), PLANT, rates, seed, KAPPA), str(t))
    for c, t in itertools.product((0.25, 0.5, 1.0), TARGETS):
        add("keda_sized", qt.run(qt.Keda(PLANT, c, t), PLANT, rates, seed, KAPPA), f"{c}@{t}")
    for way, remembers, head in itertools.product(("joint", "knob", "order"), (False, True), HEADS):
        add(way + ("_memory" if remembers else ""), qt.run(qt.Planner(way, remembers, W, head, KAPPA), PLANT, rates, seed, KAPPA), str(head))
    if share == 0.6:
        a, b, k, o, t = TUNED[sigma]
        makes = {"noise joint": lambda: qt.Planner("joint", False, W, a, KAPPA), "noise joint_memory": lambda: qt.Planner("joint", True, W, b, KAPPA),
                 "noise knob_memory": lambda: qt.Planner("knob", True, W, k, KAPPA), "noise order_memory": lambda: qt.Planner("order", True, W, o, KAPPA),
                 "noise keda_vpa": lambda: qt.keda_vpa(PLANT, t), "noise fixed": lambda: qt.Fixed(1, 2.0), "noise fixed2": lambda: qt.Fixed(2, 1.0)}
        for (name, make), route in itertools.product(makes.items(), range(8)):
            add(name, qt.run(make(), PLANT, rates, route, KAPPA), "", route)
    return rows

if __name__ == "__main__":
    shard, shards, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    cases = list(itertools.product(SHARES, SIGMAS, SHAPES, SEEDS))[shard::shards]
    with ProcessPoolExecutor(4) as pool:
        rows = [r for some in pool.map(one, cases) for r in some]
    pd.DataFrame(rows, columns="share sigma shape seed arm setting route J cost late requests".split()).to_csv(out, index=False)
    print(len(cases), "cases,", len(rows), "runs")
