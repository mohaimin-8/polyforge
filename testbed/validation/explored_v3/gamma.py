"""How much does the request-level model depend on the host law's slope? Known cells."""
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explore as ex
from explore import cs, score
cal = {t: ex.tier_cal(t) for t in ("small", "mid")}
for g in (-0.17, -0.20, -0.2289, -0.26):
    out = []
    for version in (1, 2):
        R = []
        for c, table, slo, meas, hits, p in ex.cells(version):
            pods = {"small": c["pools"][0], "mid": c["pools"][1]}; res = []
            for rep in range(5):
                rng = np.random.default_rng([version, c["cell"], rep])
                arr = [(r["t"], cs.PINS[r["tenant"]], r["seq"] in hits, not r["warmup"], float(rng.choice(cal[cs.PINS[r["tenant"]]]["work"]))) for r in table]
                res.append(ex.simulate(arr, pods, cal, g, rng, slo))
            R.append((np.mean(res, axis=0)[0], meas[0]))
        R = np.array(R); e = np.abs(R[:, 0] - R[:, 1]) / np.maximum(R[:, 1], 1e-12)
        out.append(f"V{version}: {np.median(e):.1%}, spearman {score.spearman(R[:, 0], R[:, 1]):+.2f}, mean diff {np.mean(R[:, 0]-R[:, 1]):+.3f}")
    print(f"request level, gamma {g:.3f}: " + " | ".join(out))
