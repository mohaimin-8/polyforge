"""Exploration on GitHub: seven arms, every free setting of each chosen on the same demands (scratch)"""
import itertools, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, "testbed/hvpa_factorial")
import pandas as pd
import queue_twin as qt

PLANT = qt.service_plant.from_calibration(Path("testbed/hvpa_hosted/calibration/calibration.json"))
SHARES, KAPPA = (0.6,), 2e-5
SIGMAS, SHAPES, SEEDS = (0.05, 0.2, 0.4), qt.workloads.all_shapes(), range(300_000, 300_016)
TARGETS, WINDOWS = (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.2), (0.0, 60.0, 300.0)
HEADS = (0.7, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)
FIXED = [(r, c) for r in range(1, 9) for c in PLANT.cpu_levels if qt.lattice.fits(r, c, PLANT.node_cpu)]

def one(case):
    share, sigma, shape, seed = case
    rates, rows = qt.demand(shape, sigma, seed, PLANT, share), []
    def add(arm, found, setting):
        rows.append((share, sigma, shape, seed, arm, setting, found["J"], found["cost"], found["late"], found["requests"]))
    for r, c in FIXED:
        add("fixed", qt.run(qt.Fixed(r, c), PLANT, rates, seed, KAPPA), f"{r}x{c}")
    for vpa, c, t, w in itertools.product((False, True), (0.25, 0.5, 1.0), TARGETS, WINDOWS):
        add("keda_vpa" if vpa else "keda", qt.run(qt.Keda(PLANT, c, t, w, vpa), PLANT, rates, seed, KAPPA), f"{c}@{t}@{int(w)}")
    for way, remembers, head in itertools.product(("joint", "knob", "order"), (False, True), HEADS):
        add(way + ("_memory" if remembers else ""), qt.run(qt.Planner(way, remembers, 8, head, KAPPA), PLANT, rates, seed, KAPPA), str(head))
    return rows

if __name__ == "__main__":
    shard, shards, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    cases = list(itertools.product(SHARES, SIGMAS, SHAPES, SEEDS))[shard::shards]
    with ProcessPoolExecutor(4) as pool:
        rows = [r for some in pool.map(one, cases) for r in some]
    pd.DataFrame(rows, columns="share sigma shape seed arm setting J cost late requests".split()).to_csv(out, index=False)
    print(len(cases), "cases,", len(rows), "runs")
