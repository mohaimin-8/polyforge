"""What each prompt's own length and a batch-by-batch pod change on the 40 known cells (before WP11c's registration).

Asked after the dress rehearsal (rehearsal_v3/): both of its cells came out worse than predicted, and both had
replayed the same prompts, longer than the calibration's on average. Compared on WP11's and WP11b's cells with the
parameters of November's loops, nothing fitted to a cell:

  primary    sizes drawn from the calibration, whatever the prompt (as planned until then)
             sizes of the cell's own prompts, the same law of the crowd
             batch by batch (batch_sim.py), prompts drawn from the calibration's
             batch by batch, the cell's own prompts
  secondary  one mean lone time for all cells (as planned until then)
             the mean lone time of the cell's own prompts
             the same, the crowd's speed that of the batches

    python explored_v3/explore_prompts.py      # writes explore_prompts.txt beside itself
"""

from __future__ import annotations

import dataclasses
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import batch_fit  # noqa: E402
import cell_schedules as cs  # noqa: E402
import known_cells  # noqa: E402
import november  # noqa: E402
import predict_queue as pq  # noqa: E402
import prompt_tokens  # noqa: E402
import queue_fit  # noqa: E402
import queue_sim as qs  # noqa: E402
import score  # noqa: E402

REPLICATIONS = 24
ROOT = HERE.parent
FITTED = november.parameters()
PLANT, HOST = queue_fit.plant(FITTED), queue_fit.host(FITTED)
ANSWERS = {t: p["answers"] for t, p in FITTED["tiers"].items()}
CALIBRATION_PROMPTS = {t: [round(r.prompt) for n in (1, *november.REPLICAS[t]) for r in november.full_requests(t, n)]
                       for t in FITTED["tiers"]}


class ByBatches(qs.Tier):
    """The step form's tier with the speed that k alike requests have in shared batches."""

    def speed(self, k: float) -> float:
        name = "small" if self.cores == 1 else "mid"
        if k <= 1.0:
            return k
        steps, answer = FITTED["tiers"][name]["batch"]["steps_s"], float(np.mean(ANSWERS[name]))
        step = float(np.interp(k, range(1, len(steps) + 1), steps))
        return self.l0_s / (self.l0_s - (steps[0] - step / k) * answer)


def own_sizes(table: Sequence[Mapping], tokens: Mapping[int, int], rng: np.random.Generator) -> list[qs.Request]:
    return [qs.Request(a.t, a.tier, max(1e-3, batch_fit.mean_request_s(FITTED["tiers"][a.tier]["batch"], a.prompt,
                                                                      a.answer)) / PLANT.tiers[a.tier].l0_s)
            for a in pq.asks_of(table, tokens, ANSWERS, rng)]


def primaries(cell: Mapping, table: Sequence[Mapping], tokens: Mapping[int, int], cache: pq.CellCache,
              slo_s: float) -> dict[str, float]:
    pods, rng = pq.pods_of(cell), np.random.default_rng([pq.SEED, cell["cell"]])
    any_prompt = {r["vector_row"]: int(rng.choice(CALIBRATION_PROMPTS[cs.PINS[r["tenant"]]])) for r in table}

    def crowd(rng: np.random.Generator) -> tuple:
        return qs.simulate(own_sizes(table, tokens, rng), pods, PLANT, rng, cache.empty())
    same = (cache, slo_s, REPLICATIONS)
    return {"sizes drawn, the crowd's law": pq.by_requests(cell, table, PLANT, *same)["attainment"],
            "own prompts, the crowd's law": pq.replicate(cell, table, crowd, slo_s, REPLICATIONS)["attainment"],
            "prompts drawn, batch by batch":
                pq.by_batches(cell, table, HOST, any_prompt, ANSWERS, *same)["attainment"],
            "own prompts, batch by batch": pq.by_batches(cell, table, HOST, tokens, ANSWERS, *same)["attainment"]}


def secondaries(cell: Mapping, table: Sequence[Mapping], tokens: Mapping[int, int], replay: pq.HitReplay,
                slo_s: float) -> dict[str, float]:
    own = pq.with_own_prompts(PLANT, FITTED, table, tokens)
    shared = dataclasses.replace(own, gamma=HOST.gamma, tiers={
        t: ByBatches(x.l0_s, x.theta, x.cores, x.sizes) for t, x in own.tiers.items()})
    return {name: pq.by_steps(cell, table, plant, replay, slo_s)["attainment"]
            for name, plant in (("steps, one mean for all cells", PLANT), ("steps, own prompts' mean", own),
                                ("steps, own prompts' mean, batches' speed", shared))}


def one_cell(name: str, cell: Mapping) -> tuple[str, dict[str, float], float]:
    _, inputs, runs, _ = known_cells.SETS[name]
    table, slo_s = cs.read_table(ROOT / inputs / f"cell{cell['cell']:02d}.csv.gz"), november.SLO_MS / 1000
    meta = cs.wp6_meta_path()
    known = pd.read_parquet(meta, columns=["doc", "key_bytes"])
    vectors = np.load(str(meta).replace(".meta.parquet", ".f32.npy"), mmap_mode="r")
    cached = (vectors, known["doc"].tolist(), known["key_bytes"].to_numpy(),
              {t: cs.CACHE_KNOB_MB[cell["cache"]] for t in cs.TENANTS})
    tokens = prompt_tokens.read(known_cells.TOKENS)
    forms = {**primaries(cell, table, tokens, pq.CellCache(table, *cached), slo_s),
             **secondaries(cell, table, tokens, pq.HitReplay(*cached), slo_s)}
    measured = [score.measure_run(r, november.SLO_MS, pq.SCORED_S)["attainment"]
                for r in score.valid_runs(ROOT / runs / f"cell{cell['cell']:02d}")]
    return name, forms, float(np.mean(measured))


def lines(rows: Sequence[tuple[str, dict[str, float], float]]) -> list[str]:
    out = [f"{'form':42s}" + "".join(f"{s:>7s}: {'error':>6s} {'mean diff.':>10s} {'Spearman':>8s}  "
                                     for s in known_cells.SETS)]
    for form in rows[0][1]:
        text = f"{form:42s}"
        for name in known_cells.SETS:
            p, o = (np.array(x) for x in zip(*((r[1][form], r[2]) for r in rows if r[0] == name)))
            text += f"{np.median(np.abs(p - o) / np.maximum(o, 1e-12)):>15.1%} {np.mean(p - o):>+10.3f} {score.spearman(p, o):>+8.2f}  "
        out.append(text.rstrip())
    return out


def main() -> int:
    jobs = [(name, cell) for name, files in known_cells.SETS.items()
            for cell in json.loads((ROOT / files[0]).read_text(encoding="utf-8"))["cells"]]
    with ProcessPoolExecutor(8) as pool:
        rows = list(pool.map(one_cell, *zip(*jobs)))
    text = "\n".join(["Attainment: median absolute error, mean of predicted minus measured, Spearman; "
                      f"{REPLICATIONS} replications", *(x.rstrip() for x in lines(rows)), ""])
    (HERE / "explore_prompts.txt").write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
