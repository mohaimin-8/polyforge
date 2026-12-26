"""Exploration: a fluid (step-level) queue with memory on the 40 measured cells."""
import sys, math, json
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
from explore import tier_cal, host_law, cells, cs, score, SLOTS, TIMEOUT

def cdf(x, mean, sigma):
    if x <= 0: return 0.0
    if sigma <= 0: return float(mean <= x)
    mu = math.log(max(mean, 1e-9)) - 0.5 * sigma * sigma
    return 0.5 * (1 + math.erf((math.log(x) - mu) / (sigma * math.sqrt(2))))

def fluid(table, hits, pods, cal, gamma, slo, dt=0.5, memory=True, sigma_mode="service"):
    cores = {"small": 1, "mid": 2}
    T = 600.0
    n_sub = int(T / dt)
    theta = {t: math.log(cal[t]["gain4"]) / math.log(SLOTS) for t in cal}
    A = {t: np.zeros(60) for t in cal}      # misses per 10 s bin
    hit_sc = sc = 0
    for r in table:
        tier = cs.PINS[r["tenant"]]
        h = r["seq"] in hits
        if not h: A[tier][min(59, int(r["t"] // 10))] += 1
        if not r["warmup"]:
            sc += 1; hit_sc += h
    N = {t: 0.0 for t in cal}
    cumA = {t: [0.0] for t in cal}; cumD = {t: [0.0] for t in cal}
    s = 0
    while s < n_sub or max(N.values()) > 1e-3:
        busy = sum(cores[t] * min(N[t], pods[t]) for t in cal)
        for t in cal:
            lam = A[t][min(59, int(s * dt // 10))] / 10 if s < n_sub else 0.0
            n = pods[t]; k = min(N[t], SLOTS * n)
            own = cores[t] * min(N[t], n)
            ref = cores[t] * min(1.0, N[t]) if N[t] > 0 else 0
            f = math.exp(gamma * max(0.0, busy - ref))
            rate = (k if k <= n else n * (k / n) ** theta[t]) / cal[t]["l0"] * f
            dep = min(N[t] + lam * dt, rate * dt)
            N[t] = N[t] + lam * dt - dep
            cumA[t].append(cumA[t][-1] + lam * dt); cumD[t].append(cumD[t][-1] + dep)
        s += 1
        if s * dt > 3000: break
    within = 0.0
    lat_sum = lat_n = 0.0
    for t in cal:
        a, d = np.array(cumA[t]), np.array(cumD[t])
        times = np.arange(len(d)) * dt
        sg = cal[t]["sigma"]
        for b in range(12, 60):
            if A[t][b] <= 0: continue
            sub = range(int(b * 10 / dt), int((b + 1) * 10 / dt))
            p = 0.0; m = 0.0
            for i in sub:
                x = 0.5 * (a[i] + a[i + 1])
                j = int(np.searchsorted(d, x))
                w = (times[min(j, len(d) - 1)] - (i + 0.5) * dt)
                w = max(w, 0.0)
                l0 = cal[t]["l0"]
                if sigma_mode == "service":     # the waiting part is certain, the service part spreads
                    serv = min(w, max(l0, w)) if w <= l0 * SLOTS / cal[t]["gain4"] else l0 * SLOTS / cal[t]["gain4"]
                    wait = max(0.0, w - serv)
                    p += cdf(slo - wait, max(serv, l0 * 0.999), sg)
                else:
                    p += cdf(slo, max(w, l0), sg)
                m += min(max(w, l0), TIMEOUT)
            within += A[t][b] * p / len(sub)
            lat_sum += A[t][b] * m / len(sub); lat_n += A[t][b]
    return (within + hit_sc) / sc, (lat_sum + 0.003 * hit_sc) / (lat_n + hit_sc)

if __name__ == "__main__":
    cal = {t: tier_cal(t) for t in ("small", "mid")}
    for t, c in cal.items():
        w = np.log(c["work"]); c["sigma"] = float(np.std(w))
    g, _ = host_law()
    print("sigma", {t: round(c["sigma"], 3) for t, c in cal.items()})
    for mode in ("service", "all"):
        for version in (1, 2):
            R = []
            for c, table, slo, meas, hits, p in cells(version):
                pods = {"small": c["pools"][0], "mid": c["pools"][1]}
                a, l = fluid(table, hits, pods, cal, g, slo, sigma_mode=mode)
                R.append((c["cell"], a, meas[0], p["attainment"], l, meas[1]))
            R = np.array(R)
            e = np.abs(R[:, 1] - R[:, 2]) / np.maximum(R[:, 2], 1e-12)
            el = np.abs(R[:, 4] - R[:, 5]) / R[:, 5]
            print(f"spread on {mode}: V{version} fluid with memory: median abs % error {np.median(e):.1%}, spearman {score.spearman(R[:, 1], R[:, 2]):+.2f}, mean diff {np.mean(R[:, 1]-R[:, 2]):+.3f}, mean abs diff {np.mean(np.abs(R[:, 1]-R[:, 2])):.3f}, latency {np.median(el):.1%}")
            if mode == "service":
                for r in R: print("  cell %2d  fluid %.3f  measured %.3f  old %.3f   mean s %.1f measured %.1f" % tuple(r))
