"""Exploration 2: request sizes from the prompts' lengths; other speed-up curves. 40 known cells, November's calibration."""
import json, math, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explore as ex
from explore import cs, score, CAL, SLOTS

root = Path(sys.argv[1])
prompts = [r["prompt"] for r in json.loads((root / "out" / "calibration_prompts.json").read_text(encoding="utf-8"))["requests"]]
nb = np.array([len(p.encode("utf-8")) for p in prompts], float)

def sizes(tier):
    r = pd.read_csv(CAL / f"{tier}_r1" / "load_curve_requests.csv")
    b = r[(r.phase == "baseline_trace") & r.latency_s.notna()].sort_values("seq")
    by = nb[: len(b)]
    # tokens from bytes (all prompts of the calibration, median regression is not needed: least squares)
    A = np.column_stack([np.ones(len(b)), by]); tok = np.linalg.lstsq(A, b.prompt_n.to_numpy(float), rcond=None)[0]
    cp = float((b.prompt_ms / b.prompt_n).median()) / 1000; cd = float((b.predicted_ms / b.predicted_n).median()) / 1000
    over = float((b.latency_s - (b.prompt_ms + b.predicted_ms) / 1000).median())
    X = np.column_stack([b.prompt_n, b.predicted_n, np.ones(len(b))]); full = np.linalg.lstsq(X, b.latency_s, rcond=None)[0]
    return {"tok": tok, "cp": cp, "cd": cd, "over": over, "gen": b.predicted_n.to_numpy(float), "full": full, "tokens": b.prompt_n.to_numpy(float), "bytes": by}

if __name__ == "__main__":
    cal = {t: ex.tier_cal(t) for t in ("small", "mid")}
    sz = {t: sizes(t) for t in cal}
    for t, s in sz.items():
        print(t, "tokens = %.1f + %.3f bytes" % tuple(s["tok"]), "cp %.4f cd %.4f over %.3f" % (s["cp"], s["cd"], s["over"]), "lsq", np.round(s["full"], 4), "mean tokens", s["tokens"].mean(), "mean gen", s["gen"].mean())
    g, _ = ex.host_law()
    for name in ("draws (as before)", "sizes from bytes"):
        for version in (1, 2):
            R = []
            for c, table, slo, meas, hits, p in ex.cells(version):
                pods = {"small": c["pools"][0], "mid": c["pools"][1]}
                res = []
                for rep in range(6):
                    rng = np.random.default_rng([version, c["cell"], rep])
                    arr = []
                    for r in table:
                        t = cs.PINS[r["tenant"]]; s = sz[t]
                        if name.startswith("draws"):
                            w = float(rng.choice(cal[t]["work"]))
                        else:
                            tokens = max(20.0, s["tok"][0] + s["tok"][1] * r["prompt_bytes"])
                            w = (s["over"] + s["cp"] * tokens + s["cd"] * float(rng.choice(s["gen"]))) / cal[t]["l0"]
                        arr.append((r["t"], t, r["seq"] in hits, not r["warmup"], w))
                    res.append(ex.simulate(arr, pods, cal, g, rng, slo))
                a, l = np.mean(res, axis=0)
                R.append((c["cell"], a, meas[0], p["attainment"], l, meas[1], np.mean([r["prompt_bytes"] for r in table])))
            R = np.array(R)
            e = np.abs(R[:, 1] - R[:, 2]) / np.maximum(R[:, 2], 1e-12); el = np.abs(R[:, 4] - R[:, 5]) / R[:, 5]
            print(f"{name}: V{version} median abs % error {np.median(e):.1%}, spearman {score.spearman(R[:, 1], R[:, 2]):+.2f}, mean diff {np.mean(R[:, 1]-R[:, 2]):+.3f}, mean abs diff {np.mean(np.abs(R[:, 1]-R[:, 2])):.3f}, latency {np.median(el):.1%}; mean bytes {R[:, 6].mean():.0f} vs calibration {nb[:30].mean():.0f}")
            if name.startswith("sizes"):
                for r in R: print("   cell %2d new %.3f measured %.3f old %.3f | mean s %.1f measured %.1f | bytes %.0f" % tuple(r))
