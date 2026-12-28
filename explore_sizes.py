"""Exploration on GitHub: does the planner's memory matter for long requests? (scratch, never committed to the project)"""
import dataclasses, itertools, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, "testbed/hvpa_factorial")
import pandas as pd
import queue_twin as qt

PLANT = qt.service_plant.from_calibration(Path("testbed/hvpa_hosted/calibration/calibration.json"))
SIZES, SHARES, KAPPA = (1, 3, 10, 30), (0.6, 1.0), 2e-5
SIGMAS, SHAPES, SEEDS = (0.05, 0.2, 0.4), qt.workloads.all_shapes(), range(300_000, 300_008)
HEADS = (0.7, 0.8, 0.9, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)
TARGETS = (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0, 1.25)
FIXED = [(r, c) for r in range(1, 9) for c in PLANT.cpu_levels if qt.lattice.fits(r, c, PLANT.node_cpu)]
W = 2

def one(case):
    size, share, sigma, shape, seed = case
    plant = dataclasses.replace(PLANT, cpu_per_request_s=size * PLANT.cpu_per_request_s, slo_s=size * PLANT.slo_s)
    rates, rows, kappa = qt.demand(shape, sigma, seed, PLANT, share) / size, [], KAPPA * size
    def add(arm, found, setting):
        rows.append((size, share, sigma, shape, seed, arm, setting, found["J"], found["cost"], found["late"], found["requests"], found["dropped"], max(found["waiting"])))
    for r, c in FIXED:
        add("fixed", qt.run(qt.Fixed(r, c), plant, rates, seed, kappa), f"{r}x{c}")
    for t in TARGETS:
        add("keda", qt.run(qt.keda_vpa(plant, t), plant, rates, seed, kappa), str(t))
    for way, remembers, head in itertools.product(("joint", "knob", "order"), (False, True), HEADS):
        add(way + ("_memory" if remembers else ""), qt.run(qt.Planner(way, remembers, W, head, kappa), plant, rates, seed, kappa), str(head))
    return rows

if __name__ == "__main__":
    shard, shards, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    cases = list(itertools.product(SIZES, SHARES, SIGMAS, SHAPES, SEEDS))[shard::shards]
    with ProcessPoolExecutor(4) as pool:
        rows = [r for some in pool.map(one, cases) for r in some]
    pd.DataFrame(rows, columns="size share sigma shape seed arm setting J cost late requests dropped peak".split()).to_csv(out, index=False)
    print(len(cases), "cases,", len(rows), "runs")
