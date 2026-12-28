"""Exploration: a request-level queue with a shared host, calibrated on the load curves only, on the 40 measured cells."""
import heapq, json, math, sys
from pathlib import Path
import numpy as np, pandas as pd
root = Path(sys.argv[1]); V = root / "validation"
for p in (root / "scripts", V, root.parent / "research" / "jcac_sim", root.parent / "research" / "plant2"):
    sys.path.insert(0, str(p))
import cell_schedules as cs, score
from check_run import read_k6_requests

CAL = V / "calibration"
SLOTS, TIMEOUT = 4, 120.0

def tier_cal(tier):
    m = json.loads((CAL / f"{tier}_r1" / "load_curve_meta.json").read_text())
    r = pd.read_csv(CAL / f"{tier}_r1" / "load_curve_requests.csv")
    b = r[(r.phase == "baseline_trace") & r.latency_s.notna()]
    return {"l0": m["l0_trace_s"], "mu": m["mu_trace_rps"], "gain4": m["mu_trace_rps"] * m["l0_trace_s"],
            "work": (b.latency_s / b.latency_s.mean()).to_numpy(), "b": b}

def host_law():
    """log speed per extra busy core, one line through both tiers' capacity curves."""
    mu = {d.name: json.loads((d / "load_curve_meta.json").read_text())["mu_trace_rps"] for d in CAL.iterdir()}
    x, y = [], []
    for n in (2, 3):
        x.append(n - 1); y.append(math.log(mu[f"small_r{n}"] / n / mu["small_r1"]))
    x.append(2); y.append(math.log(mu["mid_r2"] / 2 / mu["mid_r1"]))
    return sum(a * b for a, b in zip(x, y)) / sum(a * a for a in x), list(zip(x, y))

def simulate(arr, pods, cal, gamma, rng, slo):
    """arr: list of (t, tier, hit, scored, work). One run; returns attainment, mean latency over answered."""
    theta = {t: math.log(cal[t]["gain4"]) / math.log(SLOTS) for t in cal}
    cores = {"small": 1, "mid": 2}
    P = [{"tier": t, "act": {}, "q": []} for t in ("small", "mid") for _ in range(pods[t])]
    ref = {"small": 1, "mid": 2}
    lat = {}
    t, i, n = 0.0, 0, len(arr)
    def rates():
        busy = sum(cores[p["tier"]] for p in P if p["act"])
        out = []
        for p in P:
            k = len(p["act"])
            if not k:
                out.append(0.0); continue
            out.append(k ** theta[p["tier"]] / k / cal[p["tier"]]["l0"] * math.exp(gamma * (busy - ref[p["tier"]])))
        return out
    while i < n or any(p["act"] or p["q"] for p in P):
        r = rates()
        nxt, who = (arr[i][0] if i < n else math.inf), None
        for j, p in enumerate(P):
            if p["act"]:
                rid = min(p["act"], key=p["act"].get)
                te = t + p["act"][rid] / r[j]
                if te < nxt:
                    nxt, who = te, (j, rid)
        # timeouts
        for j, p in enumerate(P):
            for rid in list(p["act"]) + p["q"]:
                te = arr[rid][0] + TIMEOUT
                if te < nxt:
                    nxt, who = te, (j, rid, "out")
        dt = nxt - t
        for j, p in enumerate(P):
            for rid in p["act"]:
                p["act"][rid] -= dt * r[j]
        t = nxt
        if who is None:
            a = arr[i]
            if a[2]:
                lat[i] = 0.003
            else:
                cand = [j for j, p in enumerate(P) if p["tier"] == a[1]]
                if len(cand) > 2:
                    cand = list(rng.choice(cand, 2, replace=False))
                load = [len(P[j]["act"]) + len(P[j]["q"]) for j in cand]
                best = [j for j, l in zip(cand, load) if l == min(load)]
                j = best[int(rng.integers(len(best)))]
                if len(P[j]["act"]) < SLOTS:
                    P[j]["act"][i] = a[4]
                else:
                    P[j]["q"].append(i)
            i += 1
            continue
        p = P[who[0]]
        if len(who) == 3:
            lat[who[1]] = math.inf
        else:
            lat[who[1]] = t - arr[who[1]][0]
        if who[1] in p["act"]:
            del p["act"][who[1]]
        else:
            p["q"].remove(who[1])
        while p["q"] and len(p["act"]) < SLOTS:
            k = p["q"].pop(0)
            p["act"][k] = arr[k][4]
    sc = [k for k in range(n) if arr[k][3]]
    L = np.array([lat[k] for k in sc])
    ok = L[np.isfinite(L)]
    return float((L <= slo).mean()), float(ok.mean()) if len(ok) else math.nan

def cells(version):
    suf = "" if version == 1 else "_v2"
    design = json.loads((V / f"cells{suf}.json").read_text())["cells"]
    preds = {p["cell"]: p for p in json.loads((V / f"predictions{suf}.json").read_text())["predictions"]}
    for c in design:
        k = c["cell"]
        table = cs.read_table(V / f"inputs{suf}" / f"cell{k:02d}.csv.gz")
        runs = score.valid_runs(V / f"runs{suf}" / f"cell{k:02d}")
        slo = preds[k]["slo_ms"] / 1000
        meas, hits = [], {}
        for r in runs:
            q = read_k6_requests(r)
            m = score.measure_run(r, slo * 1000, 480.0)
            meas.append((m["attainment"], m["mean_latency_s"]))
            for x in q:
                if x["cache"] == "hit":
                    hits[x["seq"]] = hits.get(x["seq"], 0) + 1
        yield c, table, slo, np.mean(meas, axis=0), {s for s, v in hits.items() if v >= 2}, preds[k]

if __name__ == "__main__":
    cal = {t: tier_cal(t) for t in ("small", "mid")}
    g, pts = host_law()
    print("host law: log speed per extra busy core", round(g, 4), [(a, round(b, 3)) for a, b in pts])
    print({t: (round(c["l0"], 2), round(c["mu"], 3), round(c["gain4"], 3)) for t, c in cal.items()})
    for version in (1, 2):
        rows = []
        for c, table, slo, meas, hits, p in cells(version):
            pods = {"small": c["pools"][0], "mid": c["pools"][1]}
            res = []
            for rep in range(6):
                rng = np.random.default_rng([version, c["cell"], rep])
                arr = [(r["t"], cs.PINS[r["tenant"]], r["seq"] in hits, not r["warmup"], float(rng.choice(cal[cs.PINS[r["tenant"]]]["work"]))) for r in table]
                res.append(simulate(arr, pods, cal, g, rng, slo))
            a, l = np.mean(res, axis=0)
            rows.append((c["cell"], a, meas[0], p["attainment"], l, meas[1]))
        R = np.array(rows)
        for name, col in (("queue + shared host", 1), ("committed prediction", 3)):
            e = np.abs(R[:, col] - R[:, 2]) / np.maximum(R[:, 2], 1e-12)
            print(f"V{version} {name}: median abs % error {np.median(e):.1%}, spearman {score.spearman(R[:, col], R[:, 2]):+.2f}, mean diff {np.mean(R[:, col]-R[:, 2]):+.3f}, mean abs diff {np.mean(np.abs(R[:, col]-R[:, 2])):.3f}")
        el = np.abs(R[:, 4] - R[:, 5]) / R[:, 5]
        print(f"V{version} mean latency: median abs % error {np.median(el):.1%}")
        for r in rows:
            print("  cell %2d  new %.3f  measured %.3f  old %.3f   mean s new %.1f measured %.1f" % r)
