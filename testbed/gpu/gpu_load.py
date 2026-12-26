"""A vLLM pool on the free T4s, loaded in loops or in cells (programme 2, WP19 step 2).

Runs on the GPU machine (research/calibration/kernels/polyforge-gpu-cells starts it there). A pool is one model on
one or more replicas; a replica is a vLLM server on GPUs of its own. Two kinds of load, both with real prompts
(databricks-dolly-15k) and answers of at most MAX_TOKENS tokens:

  loops   closed loops for the calibration: a fixed number of requests in flight at a replica
  cells   schedules written before the run: every request is sent at its time, whatever has come back

A pool's requests are balanced as the testbed's proxy does it: two random picks among the replicas, with
replacement, the second one only if it holds fewer requests. One row per request, on the client's clock.

    python gpu_load.py loops --out OUT
    python gpu_load.py cells --design cells/cells.json --round 0 --out OUT      # drawn by gpu_cells.py
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import gzip
import json
import os
import random
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass
from itertools import cycle
from pathlib import Path
from typing import Awaitable, Callable, Iterator, Mapping, Sequence

MAX_TOKENS = 48              # the testbed's limit (testbed/validation/calibrate_queue.py)
TIMEOUT_S = 120.0            # the testbed's client gives up after this
SLOTS = 64                   # requests a replica runs at once (--max-num-seqs)
READY_S = 1500.0             # downloading and compiling the 7B model takes minutes
MAX_PROMPT_CHARS = 4000      # leaves room for the answer in a context of 2048 tokens
PROMPT_SEED = 20261227
CALIBRATION_PROMPTS = 5000   # the loops use the first ones of the shuffled order, the cells the others
DOLLY = ("https://huggingface.co/datasets/databricks/databricks-dolly-15k/resolve/"
         "bdd27f4d94b9c1f951818a7da7fd7aeea5dbff1a/databricks-dolly-15k.jsonl")
FIELDS = ("name", "i", "replica", "due_s", "start_s", "end_s", "ahead", "prompt_tokens", "answer_tokens", "error")
LEVELS = (2, 4, 8, 16, 32, 64, 96)
BOTH_LEVELS = (8, 64)
ALONE_N = 30
LOOP_S = 60.0
SKIP_S = 10.0                # a loop's first seconds are not used

Send = Callable[[int, str], Awaitable[tuple[int, int]]]


@dataclass(frozen=True)
class Model:
    name: str
    revision: str
    gpus: int                # per replica
    replicas: int            # as many as the machine's two T4s hold


MODELS = {
    "mid": Model("Qwen/Qwen2.5-3B-Instruct", "aa8e72537993ba99e69dfaafa59ed015b17504d1", 1, 2),
    "large": Model("Qwen/Qwen2.5-7B-Instruct", "a09a35458c702b33eeacc393d103063234e8bc28", 2, 1),
}


@dataclass(frozen=True)
class Loop:
    """`workers[r]` requests in flight at replica r, for `seconds` or until `requests` are done."""
    name: str
    workers: tuple[int, ...]
    seconds: float = LOOP_S
    requests: int | None = None


def single_requests(name: str, replica: int, replicas: int) -> Loop:
    return Loop(f"{name}_{replica}", tuple(int(r == replica) for r in range(replicas)), requests=ALONE_N)


def loops(model: Model) -> tuple[Loop, ...]:
    """A warm-up, single requests at each replica, every level at the first replica, and both replicas together."""
    n = model.replicas

    def at(replica: int, k: int) -> tuple[int, ...]:
        return tuple(k if r == replica else 0 for r in range(n))

    alone = [single_requests("alone_first", r, n) for r in range(n)]
    levels = [Loop(f"level_{k}", at(0, k)) for k in LEVELS]
    both = [Loop(f"both_{k}", (k,) * n) for k in BOTH_LEVELS] if n > 1 else []
    return (Loop("warm", (16,) * n, 30.0), *alone, *levels, *both, single_requests("alone_last", 0, n))


def usable_prompts(lines: Sequence[str], seed: int = PROMPT_SEED) -> list[str]:
    """The data set's instructions with their context, those that fit, in a seeded order."""
    texts = []
    for line in lines:
        d = json.loads(line)
        text = d["instruction"] + (f"\n\n{d['context']}" if d["context"] else "")
        if len(text) <= MAX_PROMPT_CHARS:
            texts.append(text)
    random.Random(seed).shuffle(texts)
    return texts


class Pool:
    """The requests each replica holds, and the pick among the replicas in use."""

    def __init__(self, replicas: int, seed: int) -> None:
        self.held, self.rng = [0] * replicas, random.Random(seed)

    def pick(self, in_use: int) -> int:
        first, second = self.rng.randrange(in_use), self.rng.randrange(in_use)
        return second if self.held[second] < self.held[first] else first


async def request(name: str, i: int, prompt: str, replica: int, due: float | None, t0: float, pool: Pool,
                  send: Send) -> dict:
    ahead, pool.held[replica] = pool.held[replica], pool.held[replica] + 1
    start = time.perf_counter() - t0
    tokens, error = (0, 0), ""
    try:
        tokens = await asyncio.wait_for(send(replica, prompt), TIMEOUT_S)
    except Exception as e:                       # kept as a row: a failed request is a result
        error = f"{type(e).__name__}: {e}"[:200]
    finally:
        pool.held[replica] -= 1
    end = time.perf_counter() - t0
    return dict(zip(FIELDS, (name, i, replica, "" if due is None else f"{due:.4f}", f"{start:.4f}", f"{end:.4f}",
                             ahead, *tokens, error)))


async def run_loop(loop: Loop, prompts: Iterator[tuple[int, str]], pool: Pool, send: Send) -> list[dict]:
    rows: list[dict] = []
    t0 = time.perf_counter()
    left = [loop.requests if loop.requests is not None else sys.maxsize]

    async def worker(replica: int) -> None:
        while left[0] > 0 and (loop.requests is not None or time.perf_counter() - t0 < loop.seconds):
            left[0] -= 1
            i, prompt = next(prompts)
            rows.append(await request(loop.name, i, prompt, replica, None, t0, pool, send))

    await asyncio.gather(*(worker(r) for r, k in enumerate(loop.workers) for _ in range(k)))
    return rows


async def run_cell(name: str, times: Sequence[float], chosen: Sequence[int], prompts: Sequence[str], in_use: int,
                   pool: Pool, send: Send) -> list[dict]:
    """Every request at its time; `chosen` holds each one's prompt."""
    t0 = time.perf_counter()
    tasks = []
    for due, i in zip(times, chosen, strict=True):
        wait = due - (time.perf_counter() - t0)
        if wait > 0:
            await asyncio.sleep(wait)
        tasks.append(asyncio.create_task(
            request(name, i, prompts[i], pool.pick(in_use), due, t0, pool, send)))
        await asyncio.sleep(0)                   # let it start before the next pick
    return list(await asyncio.gather(*tasks))


def server_command(model: Model, port: int) -> list[str]:
    return [sys.executable, "-m", "vllm.entrypoints.openai.api_server", "--model", model.name,
            "--revision", model.revision, "--tokenizer-revision", model.revision, "--served-model-name", "pool",
            "--dtype", "float16", "--tensor-parallel-size", str(model.gpus), "--max-num-seqs", str(SLOTS),
            "--max-model-len", "2048", "--gpu-memory-utilization", "0.85", "--no-enable-prefix-caching",
            "--generation-config", "vllm", "--disable-uvicorn-access-log", "--port", str(port)]


def gpus_of(model: Model, replica: int) -> str:
    return ",".join(str(replica * model.gpus + g) for g in range(model.gpus))


class Servers:
    """One model's replicas, each a vLLM server with its log in `out`."""

    def __init__(self, tier: str, out: Path, first_port: int = 8101) -> None:
        self.tier, self.model, self.out = tier, MODELS[tier], out
        self.ports = [first_port + r for r in range(self.model.replicas)]
        self.processes: list[subprocess.Popen] = []

    def __enter__(self) -> Servers:
        for r, port in enumerate(self.ports):
            log = open(self.out / f"server_{self.tier}_{r}.log", "ab")
            env = {**os.environ, "CUDA_VISIBLE_DEVICES": gpus_of(self.model, r)}
            self.processes.append(subprocess.Popen(server_command(self.model, port), env=env, stdout=log,
                                                   stderr=subprocess.STDOUT))
        try:
            self.wait_ready()
        except BaseException:
            self.__exit__()
            raise
        return self

    def wait_ready(self) -> None:
        t0 = time.time()
        for r, port in enumerate(self.ports):
            while True:
                if self.processes[r].poll() is not None:
                    raise RuntimeError(f"{self.tier} replica {r} exited with {self.processes[r].returncode}")
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5).close()
                    break
                except OSError:
                    if time.time() - t0 > READY_S:
                        raise RuntimeError(f"{self.tier} replica {r} not ready after {READY_S:.0f} s") from None
                    time.sleep(3)
        print(f"{self.tier}: {len(self.ports)} replica(s) ready after {time.time() - t0:.0f} s", flush=True)

    def __exit__(self, *_: object) -> None:
        for p in self.processes:
            p.terminate()
        for p in self.processes:
            try:
                p.wait(60)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


def http_send(session, ports: Sequence[int]) -> Send:
    async def send(replica: int, prompt: str) -> tuple[int, int]:
        body = {"model": "pool", "messages": [{"role": "user", "content": prompt}], "max_tokens": MAX_TOKENS,
                "temperature": 0}
        async with session.post(f"http://127.0.0.1:{ports[replica]}/v1/chat/completions", json=body) as r:
            answer = await r.json()
            if r.status != 200:
                raise RuntimeError(f"HTTP {r.status}: {str(answer)[:120]}")
            return answer["usage"]["prompt_tokens"], answer["usage"]["completion_tokens"]
    return send


def loop_prompts(prompts: Sequence[str]) -> Iterator[tuple[int, str]]:
    """The loops' prompts with their numbers, from the start again if a fast pool uses them all."""
    return cycle(list(enumerate(prompts[:CALIBRATION_PROMPTS])))


def write_rows(path: Path, rows: Sequence[Mapping]) -> None:
    with gzip.open(path, "wt", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def summary(rows: Sequence[Mapping], seconds: float) -> str:
    good = sorted(float(r["end_s"]) - float(r["start_s"]) for r in rows if not r["error"])
    middle = good[len(good) // 2] if good else float("nan")
    return f"{len(rows)} requests, {len(rows) - len(good)} failed, median {middle:.2f} s, took {seconds:.0f} s"


async def with_client(servers: Servers, work: Callable[[Send], Awaitable[None]]) -> None:
    import aiohttp                               # comes with vLLM

    connector, no_limit = aiohttp.TCPConnector(limit=0), aiohttp.ClientTimeout(total=None)
    async with aiohttp.ClientSession(connector=connector, timeout=no_limit) as session:
        await work(http_send(session, servers.ports))


def do_loops(prompts: Sequence[str], out: Path) -> dict:
    """The calibration: every loop of every model. A file per loop, so a stop loses one loop."""
    record: dict = {}
    for tier, model in MODELS.items():
        numbered = loop_prompts(prompts)
        with Servers(tier, out) as servers:
            async def work(send: Send) -> None:
                pool = Pool(model.replicas, PROMPT_SEED)
                for loop in loops(model):
                    t0 = time.time()
                    rows = await run_loop(loop, numbered, pool, send)
                    write_rows(out / f"{tier}_{loop.name}.csv.gz", rows)
                    record[f"{tier}_{loop.name}"] = {"tier": tier, "workers": loop.workers, "started_unix": t0,
                                                     "skip_s": SKIP_S, "seconds": loop.seconds}
                    print(f"{tier} {loop.name}: {summary(rows, time.time() - t0)}", flush=True)
            asyncio.run(with_client(servers, work))
    return record


def read_table(path: Path) -> tuple[list[float], list[int]]:
    """A cell's times and prompt numbers."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return [float(r["t"]) for r in rows], [int(r["prompt"]) for r in rows]


def do_cells(folder: Path, round_: int, prompts: Sequence[str], out: Path) -> dict:
    """One round of the cells: a model's cells together, in the round's order, then its single requests again."""
    design = json.loads((folder / "cells.json").read_text(encoding="utf-8"))
    cells = {c["cell"]: c for c in design["cells"]}
    record: dict = {}
    for tier, order in design["rounds"][round_]:
        with Servers(tier, out) as servers:
            async def work(send: Send) -> None:
                pool = Pool(MODELS[tier].replicas, design["pick_seeds"][round_])
                for number in order:
                    name, t0 = f"cell{number:02d}", time.time()
                    times, chosen = read_table(folder / "inputs" / f"{name}.csv.gz")
                    rows = await run_cell(name, times, chosen, prompts, cells[number]["replicas"], pool, send)
                    write_rows(out / f"{name}.csv.gz", rows)
                    record[name] = {"tier": tier, "started_unix": t0}
                    # no latency here: nobody looks at one before every run is done
                    print(f"{name}: {len(rows)} requests, {sum(1 for r in rows if r['error'])} failed, "
                          f"took {time.time() - t0:.0f} s", flush=True)
                numbered = loop_prompts(prompts)
                for r in range(MODELS[tier].replicas):
                    loop = single_requests("alone_after", r, MODELS[tier].replicas)
                    write_rows(out / f"{tier}_{loop.name}.csv.gz", await run_loop(loop, numbered, pool, send))
            asyncio.run(with_client(servers, work))
    return record


def environment() -> dict:
    from importlib.metadata import version

    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parent, capture_output=True,
                            text=True).stdout.strip()
    gpus = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
                          capture_output=True, text=True).stdout.strip().splitlines()
    return {"commit": commit, "python": sys.version.split()[0], "cpus": os.cpu_count(), "gpus": gpus,
            **{p: version(p) for p in ("vllm", "torch", "transformers")}}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("kind", choices=("loops", "cells"))
    ap.add_argument("--design", type=Path)
    ap.add_argument("--round", type=int, default=0)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if (args.kind == "cells") != (args.design is not None):
        ap.error("--design goes with cells")
    args.out.mkdir(parents=True, exist_ok=False)
    with urllib.request.urlopen(DOLLY, timeout=120) as r:
        prompts = usable_prompts(r.read().decode("utf-8").splitlines())
    watch = subprocess.Popen(["nvidia-smi", "--query-gpu=timestamp,index,clocks.sm,temperature.gpu,power.draw,"
                              "utilization.gpu", "--format=csv,noheader,nounits", "-l", "5"],
                             stdout=open(args.out / "gpu.csv", "wb"))
    try:
        record = (do_loops(prompts, args.out) if args.kind == "loops"
                  else do_cells(args.design.parent, args.round, prompts, args.out))
    finally:
        watch.terminate()
    meta = {"kind": args.kind, "round": args.round, "environment": environment(), "slots": SLOTS,
            "max_tokens": MAX_TOKENS, "prompts": len(prompts), "runs": record}
    (args.out / "meta.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
