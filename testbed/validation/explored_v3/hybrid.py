"""Exploration: the registered step model plus a backlog (and the shared host), on the 40 known cells;
and the request-level model with Envoy's real pick (two draws with replacement)."""
import sys, math, json
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explore as ex
from explore import tier_cal, host_law, cells, cs, score, SLOTS, TIMEOUT
from fluid import cdf
import predict as pr

P2 = {t: pr.calibrate(ex.CAL / f"{t}_r1") for t in ("small", "mid")}

def congestion(rho, a):
    return (1 - min(rho, 0.95)) ** (-a)

def hybrid(table, hits, pods, cal, gamma, slo, memory=True, host=True, iters=6, sub=20, cap_static=False):
    """Step model: latency = L0 x congestion(min(rho, .95)) + wait of the backlog ahead; backlog carried over."""
    cores = {"small": 1, "mid": 2}
    miss = {t: np.zeros(60) for t in cal}; hit_sc = sc = 0
    for r in table:
        tier = cs.PINS[r["tenant"]]; h = r["seq"] in hits
        if not h: miss[tier][min(59, int(r["t"] // 10))] += 1
        if not r["warmup"]: sc += 1; hit_sc += h
    B = {t: 0.0 for t in cal}            # requests' worth of work left over
    within = ls = ln = 0.0
    for b in range(60):
        busy = {t: min(pods[t], 0.0) for t in cal}
        out = {}
        for _ in range(iters):
            for t in cal:
                other = "mid" if t == "small" else "small"
                n = pods[t]
                own_busy = busy[t]
                extra = cores[t] * max(0.0, own_busy - 1) + cores[other] * busy[other] if host else 0.0
                f = math.exp(gamma * extra)
                l0, cap = cal[t]["l0"] / f, n * cal[t]["mu"] * f       # requests/s
                W, C = miss[t][b], cap * 10
                rho = W / C
                B0 = B[t] if memory else 0.0
                serv = l0 * congestion(1.0 if B0 > 0 else rho, P2[t]["a"])
                waits = np.maximum(0.0, B0 + (W - C) * (np.arange(sub) + 0.5) / sub) / cap
                if not memory: waits = waits * 0
                lat = serv + waits.mean()
                inflight = (W / 10) * serv + (B0 + max(0.0, B0 + W - C)) / 2
                busy[t] = 0.5 * busy[t] + 0.5 * min(n, inflight)
                out[t] = (W, C, cap, serv, waits)
        for t in cal:
            W, C, cap, serv, waits = out[t]
            if memory: B[t] = min(max(0.0, B[t] + W - C), cap * TIMEOUT)
            if b >= 12 and W > 0:
                sg = cal[t]["sigma"]
                p = np.mean([cdf(slo - w, serv, sg) if w + serv < TIMEOUT else 0.0 for w in waits])
                within += W * p; ls += W * min(serv + waits.mean(), TIMEOUT); ln += W
    return (within + hit_sc) / sc, (ls + 0.003 * hit_sc) / (ln + hit_sc)

def envoy(arr, pods, cal, gamma, rng, slo):
    """explore.simulate with the two draws made with replacement, as Envoy's source does."""
    class R:                                    # patch choice(): two draws with replacement
        def choice(self, cand, k, replace=False): return [cand[int(rng.integers(len(cand)))] for _ in range(k)]
        def integers(self, n): return rng.integers(n)
    return ex.simulate(arr, pods, cal, gamma, R(), slo)

if __name__ == "__main__":
    cal = {t: tier_cal(t) for t in ("small", "mid")}
    for c in cal.values(): c["sigma"] = float(np.std(np.log(c["work"])))
    g, _ = host_law()
    print("a", {t: round(P2[t]["a"], 3) for t in P2}, "sigma", {t: round(c["sigma"], 2) for t, c in cal.items()})
    def report(name, f):
        out = []
        for version in (1, 2):
            R = []
            for c, table, slo, meas, hits, p in cells(version):
                pods = {"small": c["pools"][0], "mid": c["pools"][1]}
                a, l = f(version, c, table, slo, hits, pods)
                R.append((a, meas[0], l, meas[1]))
            R = np.array(R); e = np.abs(R[:, 0] - R[:, 1]) / np.maximum(R[:, 1], 1e-12)
            out.append(f"V{version}: {np.median(e):.1%}, rho {score.spearman(R[:, 0], R[:, 1]):+.2f}, diff {np.mean(R[:, 0]-R[:, 1]):+.3f}, abs {np.mean(np.abs(R[:, 0]-R[:, 1])):.3f}, lat {np.median(np.abs(R[:, 2]-R[:, 3])/R[:, 3]):.0%}")
        print(f"{name:42s} " + " | ".join(out), flush=True)
    report("step + backlog + host", lambda v, c, table, slo, hits, pods: hybrid(table, hits, pods, cal, g, slo))
    report("step + backlog, no host", lambda v, c, table, slo, hits, pods: hybrid(table, hits, pods, cal, g, slo, host=False))
    report("step + host, no backlog", lambda v, c, table, slo, hits, pods: hybrid(table, hits, pods, cal, g, slo, memory=False))
    def req(simulate, scale=1.0):
        cc = {t: {**cal[t], "gain4": cal[t]["gain4"] * scale} for t in cal}
        def f(v, c, table, slo, hits, pods):
            res = []
            for rep in range(6):
                rng = np.random.default_rng([v, c["cell"], rep])
                arr = [(r["t"], cs.PINS[r["tenant"]], r["seq"] in hits, not r["warmup"], float(rng.choice(cal[cs.PINS[r["tenant"]]]["work"]))) for r in table]
                res.append(simulate(arr, pods, cc, g, rng, slo))
            return np.mean(res, axis=0)
        return f
    import explore
    src = Path(explore.__file__).read_text().replace("if len(cand) > 2:", "if len(cand) > 1:")
    ns = {"__name__": "x", "__file__": explore.__file__}; exec(compile(src, "x", "exec"), ns)
    def envoy2(arr, pods, cc, gamma, rng, slo):
        class R:
            def choice(self, cand, k, replace=False): return [cand[int(rng.integers(len(cand)))] for _ in range(k)]
            def integers(self, n): return rng.integers(n)
        return ns["simulate"](arr, pods, cc, gamma, R(), slo)
    report("requests, two different pods", req(ex.simulate))
    report("requests, Envoy's real pick", req(envoy2))
    report("requests, Envoy's pick, gain +5%", req(envoy2, 1.05))
    report("requests, Envoy's pick, gain -5%", req(envoy2, 0.95))
