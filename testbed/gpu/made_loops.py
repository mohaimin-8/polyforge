"""For the tests: a model server that works batch after batch by a known law, and the loops a client runs on it."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "validation"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import batch_sim as bs  # noqa: E402
import gpu_load  # noqa: E402

STEPS_S = (0.050, 0.044, 0.038, 0.034, 0.036, 0.044, 0.060)      # one answer alone runs at a low clock
COSTS = bs.Costs(tuple(np.interp(range(1, gpu_load.SLOTS + 1), gpu_load.LEVELS, STEPS_S)), per_prompt_s=0.0003,
                 prompt_fixed_s=0.004, cores=1)
SPEED = {1: 1.0, 2: 0.9}         # of a replica in a pool of so many
HEARD_S = (0.001, 0.004)         # until the client hears of something, and until the server gets a request
SECONDS, SKIP_S = 30.0, 5.0
PROMPTS = 6000


def prompts(seed: int = 3) -> list[gpu_load.Prompt]:
    rng = np.random.default_rng(seed)
    return [gpu_load.Prompt(f"p{i}", int(r), int(w)) for i, (r, w) in enumerate(
        zip(rng.integers(25, 500, PROMPTS), np.clip(rng.lognormal(3.8, 0.8, PROMPTS), 8, 128).astype(int)))]


class Replica:
    """A server that works as batch_sim's pods do, and k clients that each send their next request at once. The first
    client's answers are streamed. The client hears of everything a little later, never the same little."""

    def __init__(self, k: int, speed: float, prompts: Sequence[gpu_load.Prompt], rng: np.random.Generator) -> None:
        self.k, self.speed, self.prompts, self.rng = k, speed, prompts, rng
        self.waiting: list[dict] = []
        self.under_way: list[dict] = []
        self.done: list[dict] = []
        self.seen: list[tuple[int, float, int]] = []

    def later(self, t: float) -> float:
        return t + float(self.rng.uniform(*HEARD_S))

    def send(self, t: float, client: int) -> None:
        i = int(self.rng.integers(len(self.prompts)))
        self.waiting.append({"i": i, "client": client, "start": t, "comes": self.later(t),
                             "left": self.prompts[i].write})
        if client == 0:
            self.seen.append((i, t, 0))

    def batch(self, now: float) -> float:
        here = sorted((r for r in self.waiting if r["comes"] <= now), key=lambda r: r["comes"])
        new = here[:gpu_load.SLOTS - len(self.under_way)]
        taken = {id(r) for r in new}
        self.waiting = [r for r in self.waiting if id(r) not in taken]
        self.under_way += new
        end = now + COSTS.batch_s(len(self.under_way), [self.prompts[r["i"]].read for r in new]) / self.speed
        for r in self.under_way:
            r["left"] -= 1
            if r["client"] == 0:
                self.seen.append((r["i"], self.later(end), self.prompts[r["i"]].write - r["left"]))
            if r["left"] == 0:
                heard = self.later(end)
                self.done.append({**r, "end": heard})
                if heard < SECONDS:
                    self.send(heard + 0.0002, r["client"])
        self.under_way = [r for r in self.under_way if r["left"]]
        return end

    def run(self) -> None:
        for client in range(self.k):
            self.send(0.0, client)
        now = 0.0
        while self.waiting or self.under_way:
            if not self.under_way:
                now = max(now, min(r["comes"] for r in self.waiting))
            now = self.batch(now)


def write(folder: Path, record: str, plan: Sequence[gpu_load.Loop], prompts: Sequence[gpu_load.Prompt],
          rng: np.random.Generator) -> None:
    """The loops' files as gpu_load.measure_loops leaves them."""
    said = {}
    for loop in plan:
        pool, rows, pieces = sum(1 for k in loop.workers if k), [], []
        for replica, k in enumerate(loop.workers):
            made = Replica(k, SPEED[pool], prompts, rng)
            made.run()
            rows += [dict(zip(gpu_load.FIELDS, (loop.name, r["i"], replica, "", f"{r['start']:.4f}", f"{r['end']:.4f}",
                                                k - 1, prompts[r["i"]].read, prompts[r["i"]].write, "")))
                     for r in made.done]
            pieces += [dict(zip(gpu_load.BATCH_FIELDS, (i, replica, f"{t:.4f}", n))) for i, t, n in made.seen]
        gpu_load.write_rows(folder / f"{loop.name}.csv.gz", rows)
        gpu_load.write_rows(folder / f"{loop.name}_batches.csv.gz", pieces, gpu_load.BATCH_FIELDS)
        said[loop.name] = {"workers": loop.workers, "skip_s": SKIP_S, "seconds": SECONDS}
    gpu_load.write_json(folder / record, said)
