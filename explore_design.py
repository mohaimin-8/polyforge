"""Exploration on GitHub: which demand level and which price of lateness leave room for autoscaling? (scratch, never committed to the project)"""
import itertools, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, "testbed/hvpa_factorial")
import pandas as pd
import queue_twin as qt

PLANT = qt.service_plant.from_calibration(Path("testbed/hvpa_hosted/calibration/calibration.json"))
SHARES, KAPPAS = (1.0, 0.6, 0.4), (1e-4, 3e-5, 1e-5)
SIGMAS, SHAPES, SEEDS = (0.05, 0.2, 0.4), qt.workloads.all_shapes(), range(300_000, 300_008)
HEADS = (1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0)
TARGETS = (0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.6, 0.8)
FIXED = [(r, c) for r in range(1, 9) for c in PLANT.cpu_levels if qt.lattice.fits(r, c, PLANT.node_cpu)]

def one(case):
    share, sigma, shape, seed = case
    rates, rows = qt.demand(shape, sigma, seed, PLANT, share), []
    def add(arm, found, width=0, setting="", kappa=0.0):
        rows.append((share, sigma, shape, seed, arm, width, setting, kappa, found["cost"], found["late"], found["requests"], found["dropped"]))
    for r, c in FIXED:
        add("fixed", qt.run(qt.Fixed(r, c), PLANT, rates, seed), setting=f"{r}x{c}")
    for t in TARGETS:
        add("keda", qt.run(qt.keda_vpa(PLANT, t), PLANT, rates, seed), setting=str(t))
    for way, remembers, width, head, kappa in itertools.product(("joint", "knob", "order"), (False, True), (1, 2, 4), HEADS, KAPPAS):
        add(way + ("_memory" if remembers else ""), qt.run(qt.Planner(way, remembers, width, head, kappa), PLANT, rates, seed, kappa), width, str(head), kappa)
    return rows

if __name__ == "__main__":
    shard, shards, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    cases = list(itertools.product(SHARES, SIGMAS, SHAPES, SEEDS))[shard::shards]
    with ProcessPoolExecutor(4) as pool:
        rows = [r for some in pool.map(one, cases) for r in some]
    pd.DataFrame(rows, columns="share sigma shape seed arm width setting kappa cost late requests dropped".split()).to_csv(out, index=False)
    print(len(cases), "cases,", len(rows), "runs")
