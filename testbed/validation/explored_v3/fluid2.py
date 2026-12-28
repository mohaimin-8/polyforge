"""Exploration: the step-level queue with memory, work arriving in lumps inside the step. Known cells."""
import sys, math
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
from explore import tier_cal, host_law, cells, cs, score, SLOTS, TIMEOUT
from fluid import cdf

def lumpy(table, hits, pods, cal, gamma, slo, rng, dt=0.5, lumps="work", per_pod=False):
    cores = {"small": 1, "mid": 2}
    n_sub = int(600 / dt)
    theta = {t: math.log(cal[t]["gain4"]) / math.log(SLOTS) for t in cal}
    miss = {t: np.zeros(60, int) for t in cal}; hit_sc = sc = 0
    for r in table:
        tier = cs.PINS[r["tenant"]]; h = r["seq"] in hits
        if not h: miss[tier][min(59, int(r["t"] // 10))] += 1
        if not r["warmup"]: sc += 1; hit_sc += h
    arr = {}
    for t in cal:                       # work landing in each sub-step, from the 10 s counts alone
        a = np.zeros(n_sub)
        for b in range(60):
            for _ in range(miss[t][b]):
                a[int(b * 10 / dt) + int(rng.integers(int(10 / dt)))] += float(rng.choice(cal[t]["work"])) if lumps == "work" else 1.0
        arr[t] = a
    N = {t: 0.0 for t in cal}; A = {t: [0.0] for t in cal}; D = {t: [0.0] for t in cal}; s = 0
    while s < n_sub or max(N.values()) > 1e-3:
        busy = sum(cores[t] * min(math.ceil(N[t] - 1e-9), pods[t]) for t in cal)
        for t in cal:
            n = pods[t]; inflow = arr[t][s] if s < n_sub else 0.0
            x = N[t] + inflow
            k = min(x, SLOTS * n)
            own = cores[t] * (1 if x > 0 else 0)
            f = math.exp(gamma * max(0.0, busy - own))
            rate = (k if k <= n else n * (k / n) ** theta[t]) / cal[t]["l0"] * f
            dep = min(x, rate * dt)
            N[t] = x - dep
            A[t].append(A[t][-1] + inflow); D[t].append(D[t][-1] + dep)
        s += 1
        if s * dt > 3000: break
    within = 0.0; ls = 0.0; ln = 0
    for t in cal:
        a, d = np.array(A[t]), np.array(D[t]); sg = cal[t]["sigma"]; l0 = cal[t]["l0"]; full = l0 * SLOTS / cal[t]["gain4"]
        for b in range(12, 60):
            if miss[t][b] == 0: continue
            p = m = w_tot = 0.0
            for i in range(int(b * 10 / dt), int((b + 1) * 10 / dt)):
                g = a[i + 1] - a[i]
                if g <= 0: continue
                j = int(np.searchsorted(d, a[i + 1] - 0.5 * g))
                w = max((j - i - 0.5) * dt, 0.0)
                serv = min(max(w, l0), full); wait = max(0.0, w - full)
                p += g * cdf(slo - wait, serv, sg); m += g * min(max(w, l0), TIMEOUT); w_tot += g
            if w_tot > 0:
                within += miss[t][b] * p / w_tot; ls += miss[t][b] * m / w_tot; ln += miss[t][b]
    return (within + hit_sc) / sc, (ls + 0.003 * hit_sc) / (ln + hit_sc)

if __name__ == "__main__":
    cal = {t: tier_cal(t) for t in ("small", "mid")}
    for c in cal.values(): c["sigma"] = float(np.std(np.log(c["work"])))
    g, _ = host_law()
    for lumps in ("requests", "work"):
        for gg in ((g,) if lumps == "requests" else (g, -0.21, -0.19)):
            out = []
            for version in (1, 2):
                R = []
                for c, table, slo, meas, hits, p in cells(version):
                    pods = {"small": c["pools"][0], "mid": c["pools"][1]}
                    a, l = np.mean([lumpy(table, hits, pods, cal, gg, slo, np.random.default_rng([version, c["cell"], r]), lumps=lumps) for r in range(5)], axis=0)
                    R.append((a, meas[0], l, meas[1]))
                R = np.array(R); e = np.abs(R[:, 0] - R[:, 1]) / np.maximum(R[:, 1], 1e-12)
                out.append(f"V{version}: {np.median(e):.1%}, spearman {score.spearman(R[:, 0], R[:, 1]):+.2f}, mean diff {np.mean(R[:, 0]-R[:, 1]):+.3f}, mean abs {np.mean(np.abs(R[:, 0]-R[:, 1])):.3f}, latency {np.median(np.abs(R[:, 2]-R[:, 3])/R[:, 3]):.1%}")
            print(f"lumps of {lumps}, gamma {gg:.3f}: " + " | ".join(out))
