"""Exploration on the 40 known cells: which law the step form should follow (four candidates).

  cumulative  queue_sim.fluid as written: a cohort has gone when as many have left as came before it
  entry       a cohort waits until fewer than slots x pods are ahead of it, then takes the crowd's service time
  arrival     the same, and a request counts itself into that crowd
  tagged      tagged.py: a request finds the mean number of others and adds itself; it gets its share of the pod's
              speed until its own size is done; the pool finishes what such requests finish
"""
import dataclasses, json, math, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
V = Path(sys.argv[1]); sys.path.insert(0, str(V))
sys.path.insert(0, str(Path(__file__).parent))
import tagged
import cell_schedules as cs, predict_queue as pq, queue_fit, queue_sim as qs, score, known_cells as kc

def run_flows(misses, pods, plant, dt, make):
    per = round(qs.STEP_S / dt)
    flows = {t: make(plant.tiers[t], pods[t], np.repeat(np.asarray(m, dtype=float) / per, per)) for t, m in misses.items()}
    inside = {t: [] for t in flows}
    s, steps = 0, max(len(f.arrivals) for f in flows.values())
    while s < steps or any(f.inside > 1e-6 for f in flows.values()):
        busy = sum(f.busy_cores() for f in flows.values())
        for t, f in flows.items():
            inside[t].append(f.inside)
            f.move(s, dt, plant, busy)
        s += 1
        if s > 4 * steps + 2000: break
    return flows, inside

def slices(flows, inside, plant, dt, self_counts):
    out = []
    for name, f in flows.items():
        left = np.asarray(f.left); room = plant.slots * f.pods; ins = inside[name]
        for s, n in enumerate(f.arrivals):
            if n <= 0: continue
            ahead = f.came[s] + 0.5 * n
            j = s if ahead - left[s] <= room else int(np.searchsorted(left, ahead - room))
            wait = 0.0 if j <= s else (j - s - 0.5) * dt
            j = min(j, len(ins) - 1)
            crowd = min(ins[j] + (1.0 if self_counts else 0.0), room) / f.pods
            service = f.tier.l0_s * max(1.0, crowd) ** (1.0 - f.tier.theta) * f.slowdown[min(j, len(f.slowdown) - 1)]
            out.append(qs.Slice(name, (s + 0.5) * dt, float(n), max(0.0, wait), service))
    return out

ORIGINAL = qs.fluid
def fluid(kind):
    def g(misses, pods, plant, dt=0.5):
        if kind == "cumulative": return ORIGINAL(misses, pods, plant, dt)
        if kind == "tagged":
            return [qs.Slice(t, m, n / q.size, 0.0, float(x)) for t, (mid, ns, q2) in tagged.stays(misses, pods, plant, dt).items()
                    for m, n, q in zip(mid, ns, q2) for x in q]
        flows, inside = run_flows(misses, pods, plant, dt, qs._Flow)
        return slices(flows, inside, plant, dt, kind == "arrival")
    return g

class Certain(qs.Tier):
    @property
    def sigma(self): return 0.0

KINDS = ("cumulative", "entry", "arrival", "tagged")
def one(job):
    name, i, parameters = job
    import pandas as pd
    cells, inputs, runs, old = (V / x for x in kc.SETS[name])
    plant = queue_fit.load_plant(Path(parameters))
    meta = cs.wp6_meta_path(); known = pd.read_parquet(meta, columns=["doc", "key_bytes"])
    vec = np.load(str(meta).replace(".meta.parquet", ".f32.npy"), mmap_mode="r")
    docs, kb = known["doc"].tolist(), known["key_bytes"].to_numpy()
    c = json.loads(cells.read_text())["cells"][i]
    table = cs.read_table(inputs / f"cell{c['cell']:02d}.csv.gz")
    knob = {t: cs.CACHE_KNOB_MB[c["cache"]] for t in cs.TENANTS}
    paths = score.valid_runs(runs / f"cell{c['cell']:02d}")
    meas = [score.measure_run(p, pq.SLO_MS, pq.SCORED_S) for p in paths]
    M = {m: float(np.mean([x[m] for x in meas])) for m in ("attainment", "mean_latency_s", "p95_latency_s")}
    rows = {}
    for k in KINDS:
        qs.fluid = fluid(k)
        # tagged's stays are certain: a lognormal without spread
        use = plant if k != "tagged" else dataclasses.replace(plant, tiers={n: Certain(**{f.name: getattr(x, f.name) for f in dataclasses.fields(x)}) for n, x in plant.tiers.items()})
        m = pq.by_steps(c, table, use, pq.HitReplay(vec, docs, kb, knob), pq.SLO_MS / 1000)
        rows[k] = [m["attainment"], M["attainment"], m["mean_latency_s"], M["mean_latency_s"], m["p95_latency_s"], M["p95_latency_s"]]
    return name, i, rows

if __name__ == "__main__":
    P = sys.argv[2]; t = time.time()
    jobs = [(name, i, P) for name in kc.SETS for i in range(len(json.loads((V / kc.SETS[name][0]).read_text())["cells"]))]
    with ProcessPoolExecutor(int(sys.argv[3])) as pool: done = list(pool.map(one, jobs))
    json.dump(done, open(sys.argv[4], "w"))
    for name in kc.SETS:
        for k in KINDS:
            r = np.array([x[2][k] for x in done if x[0] == name]); e = np.abs(r[:, 0] - r[:, 1]) / np.maximum(r[:, 1], 1e-12)
            print(f"{name:5s} {k:10s}: attainment error {np.median(e):.1%}, spearman {score.spearman(r[:, 0], r[:, 1]):+.2f}, mean diff {np.mean(r[:, 0] - r[:, 1]):+.3f}, mean |diff| {np.mean(np.abs(r[:, 0] - r[:, 1])):.3f}, mean latency {np.median(np.abs(r[:, 2] - r[:, 3]) / r[:, 3]):.1%}, p95 {np.median(np.abs(r[:, 4] - r[:, 5]) / r[:, 5]):.1%}", flush=True)
    print(f"{time.time() - t:.0f} s")
