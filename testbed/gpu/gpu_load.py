"""A vLLM pool on the free T4s, loaded in loops or in cells (programme 2, WP19 step 2).

Runs on the GPU machine (research/calibration/kernels/polyforge-gpu-cells starts it there). A pool is one model on
one or more replicas; a replica is a vLLM server on GPUs of its own. The prompts are databricks-dolly-15k's. Every
answer is as long as the data set's own, MIN_ANSWER to MAX_ANSWER tokens, whatever the model would have said
(max_tokens with ignore_eos, as in vLLM's own benchmark), so the work of a request is known before it is sent.

  probe   a few loops under each of the server's settings in ENGINES, to choose one for these cards
  loops   closed loops for the calibration: a fixed number of requests in flight at a replica, one of them streamed,
          so that the end of every batch is seen
  cells   schedules written before the run: every request is sent at its time, whatever has come back

A pool's requests are balanced as the testbed's proxy does it: two random picks among the replicas, with
replacement, the second one only if it holds fewer requests. One row per request, on the client's clock.

    python gpu_load.py probe --out OUT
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
from typing import AsyncIterable, Awaitable, Callable, Iterator, Mapping, Sequence

MIN_ANSWER, MAX_ANSWER = 8, 128      # tokens
MAX_READ = 1024              # tokens of a prompt; leaves room for the answer in a context of 2048
TIMEOUT_S = 120.0            # the testbed's client gives up after this
SLOTS = 64                   # requests a replica runs at once (--max-num-seqs)
READY_S = 1500.0             # downloading and compiling the 7B model takes minutes
HELD_MHZ = 1005              # the cards' clock if the machine lets us hold it: at full load their 70 W allow 1350
PROMPT_SEED = 20261227
CALIBRATION_PROMPTS = 5000   # the loops use the first ones of the shuffled order, the cells the others
DOLLY = ("https://huggingface.co/datasets/databricks/databricks-dolly-15k/resolve/"
         "bdd27f4d94b9c1f951818a7da7fd7aeea5dbff1a/databricks-dolly-15k.jsonl")
FIELDS = ("name", "i", "replica", "due_s", "start_s", "end_s", "ahead", "prompt_tokens", "answer_tokens", "error")
BATCH_FIELDS = ("i", "replica", "t_s", "written")
STREAMED = {"stream": True, "stream_options": {"include_usage": True, "continuous_usage_stats": True}}
LEVELS = (2, 4, 8, 16, 32, 64, 96)
BOTH_LEVELS = (8, 64)
TURNS = 2                    # every level is measured so often, each time in an order of its own
LOOP_S = 90.0
SKIP_S = 20.0                # a loop's first seconds are not used
# The server's settings on trial. These cards are too old for FlashAttention 2 (compute capability 7.5). vLLM 0.11's
# only engine then takes FlexAttention, which reached 114 tokens/s with 64 requests, and its xformers refuses the
# cards. vLLM 0.9.2 still has the engine before that one, whose xformers runs on them.
ENGINES: dict[str, tuple[tuple[str, ...], dict[str, str]]] = {
    "graphs": ((), {"VLLM_USE_V1": "0"}),
    "eager": (("--enforce-eager",), {"VLLM_USE_V1": "0"}),
}
ENGINE = "eager"


@dataclass(frozen=True)
class Prompt:
    text: str
    read: int                # tokens the server reads, its chat template's included
    write: int               # tokens it has to write


Seen = Callable[[int], None]             # hears how many tokens a streamed answer has, whenever it has more
Send = Callable[[int, Prompt, Seen | None], Awaitable[tuple[int, int]]]
Count = Callable[[str, bool], int]       # tokens of a text, as a chat's only message or by itself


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
    """`workers[r]` requests in flight at replica r for `seconds`."""
    name: str
    workers: tuple[int, ...]
    seconds: float = LOOP_S


def at(replica: int, k: int, replicas: int) -> tuple[int, ...]:
    return tuple(k if r == replica else 0 for r in range(replicas))


def single_requests(name: str, replicas: int) -> list[Loop]:
    """One request at a time, at each replica in turn."""
    return [Loop(f"{name}_{r}", at(r, 1, replicas)) for r in range(replicas)]


def warm_up(replicas: int) -> list[Loop]:
    return [Loop("warm", (16,) * replicas, 60.0), Loop("warm_alone", (1,) * replicas, 30.0)]


def loops(model: Model) -> list[Loop]:
    """A warm-up, single requests, every level at the first replica and at both together, and single requests again."""
    n, rng = model.replicas, random.Random(PROMPT_SEED)
    busy = [(f"level_{k}", at(0, k, n)) for k in LEVELS]
    busy += [(f"both_{k}", (k,) * n) for k in BOTH_LEVELS] if n > 1 else []
    turns = [Loop(f"{name}_{turn}", workers) for turn in range(TURNS) for name, workers in rng.sample(busy, len(busy))]
    return [*warm_up(n), *single_requests("alone_first", n), *turns, *single_requests("alone_last", n)]


def probe_loops(model: Model) -> list[Loop]:
    n = model.replicas
    return [*warm_up(n), Loop("alone_first_0", at(0, 1, n), 60.0),
            *(Loop(f"level_{k}_0", at(0, k, n), 60.0) for k in (8, 64)), Loop("both_64_0", (64,) * n, 60.0)]


def usable_prompts(lines: Sequence[str], count: Count, seed: int = PROMPT_SEED) -> list[Prompt]:
    """The data set's instructions with their context, those that fit, in a seeded order, each with its lengths."""
    prompts = []
    for line in lines:
        d = json.loads(line)
        text = d["instruction"] + (f"\n\n{d['context']}" if d["context"] else "")
        read = count(text, True)
        if read <= MAX_READ:
            prompts.append(Prompt(text, read, min(MAX_ANSWER, max(MIN_ANSWER, count(d["response"], False)))))
    random.Random(seed).shuffle(prompts)
    return prompts


def token_counter(model: Model) -> Count:
    """By the model's own tokenizer; the two models share it."""
    from transformers import AutoTokenizer       # comes with vLLM

    tokenizer = AutoTokenizer.from_pretrained(model.name, revision=model.revision)

    def count(text: str, chat: bool) -> int:
        if chat:
            message = [{"role": "user", "content": text}]
            text = tokenizer.apply_chat_template(message, tokenize=False, add_generation_prompt=True)
        return len(tokenizer.encode(text, add_special_tokens=False))
    return count


class Pool:
    """The requests each replica holds, and the pick among the replicas in use."""

    def __init__(self, replicas: int, seed: int) -> None:
        self.held, self.rng = [0] * replicas, random.Random(seed)

    def pick(self, in_use: int) -> int:
        first, second = self.rng.randrange(in_use), self.rng.randrange(in_use)
        return second if self.held[second] < self.held[first] else first


async def request(name: str, i: int, prompt: Prompt, replica: int, due: float | None, t0: float, pool: Pool,
                  send: Send, seen: Seen | None = None) -> dict:
    ahead, pool.held[replica] = pool.held[replica], pool.held[replica] + 1
    start = time.perf_counter() - t0
    tokens, error = (0, 0), ""
    try:
        tokens = await asyncio.wait_for(send(replica, prompt, seen), TIMEOUT_S)
    except Exception as e:                       # kept as a row: a failed request is a result
        error = f"{type(e).__name__}: {e}"[:200]
    finally:
        pool.held[replica] -= 1
    end = time.perf_counter() - t0
    return dict(zip(FIELDS, (name, i, replica, "" if due is None else f"{due:.4f}", f"{start:.4f}", f"{end:.4f}",
                             ahead, *tokens, error)))


async def run_loop(loop: Loop, prompts: Iterator[tuple[int, Prompt]], pool: Pool,
                   send: Send) -> tuple[list[dict], list[dict]]:
    """The loop's requests, and the ends of the batches as the first worker at every replica saw them."""
    rows: list[dict] = []
    batches: list[dict] = []
    t0 = time.perf_counter()

    def watch(i: int, replica: int) -> Seen:
        def seen(written: int) -> None:
            batches.append(dict(zip(BATCH_FIELDS, (i, replica, f"{time.perf_counter() - t0:.4f}", written))))
        seen(0)
        return seen

    async def worker(replica: int, watches: bool) -> None:
        while time.perf_counter() - t0 < loop.seconds:
            i, prompt = next(prompts)
            rows.append(await request(loop.name, i, prompt, replica, None, t0, pool, send,
                                      watch(i, replica) if watches else None))

    await asyncio.gather(*(worker(r, place == 0) for r, k in enumerate(loop.workers) for place in range(k)))
    return rows, batches


async def run_cell(name: str, times: Sequence[float], chosen: Sequence[int], prompts: Sequence[Prompt], in_use: int,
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


def server_command(model: Model, port: int, engine: str = ENGINE) -> list[str]:
    return [sys.executable, "-m", "vllm.entrypoints.openai.api_server", "--model", model.name,
            "--revision", model.revision, "--tokenizer-revision", model.revision, "--served-model-name", "pool",
            "--dtype", "float16", "--tensor-parallel-size", str(model.gpus), "--max-num-seqs", str(SLOTS),
            "--max-model-len", "2048", "--gpu-memory-utilization", "0.85", "--no-enable-prefix-caching",
            "--generation-config", "vllm", "--disable-uvicorn-access-log", "--port", str(port), *ENGINES[engine][0]]


def gpus_of(model: Model, replica: int) -> str:
    return ",".join(str(replica * model.gpus + g) for g in range(model.gpus))


class Servers:
    """One model's replicas, each a vLLM server with its log in `out`."""

    def __init__(self, tier: str, out: Path, engine: str = ENGINE, first_port: int = 8101) -> None:
        self.tier, self.model, self.out, self.engine = tier, MODELS[tier], out, engine
        self.ports = [first_port + r for r in range(self.model.replicas)]
        self.processes: list[subprocess.Popen] = []

    def __enter__(self) -> Servers:
        for r, port in enumerate(self.ports):
            log = open(self.out / f"server_{self.tier}_{r}.log", "ab")
            env = {**os.environ, **ENGINES[self.engine][1], "CUDA_VISIBLE_DEVICES": gpus_of(self.model, r)}
            self.processes.append(subprocess.Popen(server_command(self.model, port, self.engine), env=env, stdout=log,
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


async def listen(lines: AsyncIterable[bytes], seen: Seen) -> dict[str, int]:
    """The last count of a streamed answer's tokens. Every piece carries one, and `seen` hears of the new ones."""
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    async for line in lines:
        if line.startswith(b"data: {"):
            told = json.loads(line[6:]).get("usage") or usage
            if told["completion_tokens"] > usage["completion_tokens"]:
                seen(told["completion_tokens"])
            usage = told
    return usage


def http_send(session, ports: Sequence[int]) -> Send:
    async def send(replica: int, prompt: Prompt, seen: Seen | None = None) -> tuple[int, int]:
        body = {"model": "pool", "messages": [{"role": "user", "content": prompt.text}], "max_tokens": prompt.write,
                "ignore_eos": True, "temperature": 0, **(STREAMED if seen else {})}
        async with session.post(f"http://127.0.0.1:{ports[replica]}/v1/chat/completions", json=body) as r:
            if r.status != 200:
                raise RuntimeError(f"HTTP {r.status}: {(await r.text())[:120]}")
            usage = await listen(r.content, seen) if seen else (await r.json())["usage"]
            return usage["prompt_tokens"], usage["completion_tokens"]
    return send


def loop_prompts(prompts: Sequence[Prompt]) -> Iterator[tuple[int, Prompt]]:
    """The loops' prompts with their numbers, from the start again if a fast pool uses them all."""
    return cycle(list(enumerate(prompts[:CALIBRATION_PROMPTS])))


def write_rows(path: Path, rows: Sequence[Mapping], fields: Sequence[str] = FIELDS) -> None:
    with gzip.open(path, "wt", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def write_loop(folder: Path, name: str, rows: Sequence[Mapping], batches: Sequence[Mapping]) -> None:
    write_rows(folder / f"{name}.csv.gz", rows)
    write_rows(folder / f"{name}_batches.csv.gz", batches, BATCH_FIELDS)


def write_lengths(path: Path, prompts: Sequence[Prompt]) -> None:
    """Every usable prompt's number and lengths: what the fit, the draw and the predictions know of it."""
    with gzip.open(path, "wt", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(("prompt", "read", "write"))
        w.writerows((i, p.read, p.write) for i, p in enumerate(prompts))


def summary(rows: Sequence[Mapping], seconds: float) -> str:
    good = sorted(float(r["end_s"]) - float(r["start_s"]) for r in rows if not r["error"])
    middle = good[len(good) // 2] if good else float("nan")
    written = sum(int(r["answer_tokens"]) for r in rows if not r["error"])
    return (f"{len(rows)} requests, {len(rows) - len(good)} failed, median {middle:.2f} s, {written / seconds:.0f} "
            f"tokens/s, took {seconds:.0f} s")


async def with_client(servers: Servers, work: Callable[[Send], Awaitable[None]]) -> None:
    import aiohttp                               # comes with vLLM

    connector, no_limit = aiohttp.TCPConnector(limit=0), aiohttp.ClientTimeout(total=None)
    async with aiohttp.ClientSession(connector=connector, timeout=no_limit) as session:
        await work(http_send(session, servers.ports))


def measure_loops(servers: Servers, plan: Sequence[Loop], prompts: Sequence[Prompt]) -> dict:
    """Every loop of one model. A file per loop, so a stop loses one loop."""
    record, numbered = {}, loop_prompts(prompts)

    async def work(send: Send) -> None:
        pool = Pool(servers.model.replicas, PROMPT_SEED)
        for loop in plan:
            name, t0 = f"{servers.tier}_{loop.name}", time.time()
            rows, batches = await run_loop(loop, numbered, pool, send)
            write_loop(servers.out, name, rows, batches)
            record[name] = {"tier": servers.tier, "workers": loop.workers, "started_unix": t0, "skip_s": SKIP_S,
                            "seconds": loop.seconds}
            print(f"{name}: {summary(rows, time.time() - t0)}", flush=True)
    asyncio.run(with_client(servers, work))
    return record


def do_loops(prompts: Sequence[Prompt], out: Path) -> dict:
    """The calibration of every model."""
    record: dict = {}
    for tier, model in MODELS.items():
        with Servers(tier, out) as servers:
            record.update(measure_loops(servers, loops(model), prompts))
    return record


def do_probe(prompts: Sequence[Prompt], out: Path) -> dict:
    """The smaller model under every setting; one that does not start is a result."""
    record: dict = {}
    for engine in ENGINES:
        print(f"--- {engine}", flush=True)
        (out / engine).mkdir()
        try:
            with Servers("mid", out / engine, engine) as servers:
                record[engine] = measure_loops(servers, probe_loops(servers.model), prompts)
        except RuntimeError as e:
            record[engine] = {"failed": str(e)}
            print(f"{engine}: {e}", flush=True)
    return record


def read_table(path: Path) -> tuple[list[float], list[int]]:
    """A cell's times and prompt numbers."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return [float(r["t"]) for r in rows], [int(r["prompt"]) for r in rows]


def do_cells(folder: Path, round_: int, prompts: Sequence[Prompt], out: Path) -> dict:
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
                for loop in single_requests("alone_after", MODELS[tier].replicas):
                    write_loop(out, f"{tier}_{loop.name}", *await run_loop(loop, numbered, pool, send))
            asyncio.run(with_client(servers, work))
    return record


def hold_clock(mhz: int = HELD_MHZ) -> dict:
    """Ask the driver to hold the cards' clock. That needs rights which a rented machine may not give: its answers go
    into the record, and gpu.csv shows the clock of every run."""
    said = {}
    for option, value in (("--lock-gpu-clocks", f"{mhz},{mhz}"), ("--applications-clocks", f"5001,{mhz}")):
        done = subprocess.run(["nvidia-smi", option, value], capture_output=True, text=True)
        said[option] = {"code": done.returncode, "said": (done.stdout + done.stderr).strip()[:300]}
    print("clock:", said, flush=True)
    return said


def environment() -> dict:
    from importlib.metadata import version

    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parent, capture_output=True,
                            text=True).stdout.strip()
    gpus = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
                          capture_output=True, text=True).stdout.strip().splitlines()
    return {"commit": commit, "python": sys.version.split()[0], "cpus": os.cpu_count(), "gpus": gpus,
            **{p: version(p) for p in ("vllm", "torch", "transformers", "xformers")}}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("kind", choices=("probe", "loops", "cells"))
    ap.add_argument("--design", type=Path)
    ap.add_argument("--round", type=int, default=0)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if (args.kind == "cells") != (args.design is not None):
        ap.error("--design goes with cells")
    args.out.mkdir(parents=True, exist_ok=False)
    with urllib.request.urlopen(DOLLY, timeout=120) as r:
        prompts = usable_prompts(r.read().decode("utf-8").splitlines(), token_counter(MODELS["mid"]))
    write_lengths(args.out / "lengths.csv.gz", prompts)
    clock = hold_clock()
    watch = subprocess.Popen(["nvidia-smi", "--query-gpu=timestamp,index,clocks.sm,temperature.gpu,power.draw,"
                              "utilization.gpu", "--format=csv,noheader,nounits", "-l", "5"],
                             stdout=open(args.out / "gpu.csv", "wb"))
    try:
        if args.kind == "cells":
            record = do_cells(args.design.parent, args.round, prompts, args.out)
        else:
            record = {"probe": do_probe, "loops": do_loops}[args.kind](prompts, args.out)
    finally:
        watch.terminate()
    meta = {"kind": args.kind, "round": args.round, "environment": environment(), "slots": SLOTS, "engine": ENGINE,
            "answers": [MIN_ANSWER, MAX_ANSWER], "clock": clock, "prompts": len(prompts), "runs": record}
    (args.out / "meta.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
