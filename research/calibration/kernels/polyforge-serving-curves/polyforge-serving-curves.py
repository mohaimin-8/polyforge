"""WP19 step 1: serving curves per tier under vLLM on the free T4 pool.

Programme 2's plan (WP19) asks, before any paid GPU hour, for "serving curves
per tier with vLLM: throughput and latency against concurrency". The free pool
(two T4s, sm_75) is route 5 of the plan: enough for serving curves, not for a
cluster. The curves are reported BESIDE plant 2's CPU-derived constants and
never pooled with them; plant 2 itself is pinned by WP14's frozen design and
is not refitted from these numbers.

What is measured, per tier and per concurrency c: c identical requests handed
to the offline engine at once (closed loop), 48 new tokens each (min == max,
greedy, fp16), REPS repetitions after WARMUP. Every request of a batch starts
at the same instant and decodes the same 48 steps, so the batch's wall time is
each request's latency; throughput is c / wall. Prefix caching is OFF, so the
identical prompts pay their prefill every time (as distinct prompts would).

The install recipe (vllm 0.11.0 + transformers 4.56.2 after removing the
image's torch, then re-exec) is the one polyforge-vllm-probe needed five
attempts to find (research/calibration/TIER_BENCH.md, 2026-09-08). Each tier
runs in a child process of its own, so an engine crash (the probe's small
tier died with EngineDeadError) costs that tier only, and is retried once
with enforce_eager=True.
"""

import csv
import importlib.util
import json
import os
import statistics
import subprocess
import sys
import time

if not os.environ.get("SERVING_CURVES_REEXEC"):
    if importlib.util.find_spec("vllm") is None:
        print("installing vllm==0.11.0 and transformers==4.56.2 ...", flush=True)
        subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "-q",
                        "torch", "torchvision", "torchaudio"], check=False)
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q",
                            "vllm==0.11.0", "transformers==4.56.2"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            for line in (r.stderr or r.stdout).strip().splitlines()[-4:]:
                print("  pip: " + line[:200], flush=True)
        print("re-executing on the new torch ...", flush=True)
    os.environ["SERVING_CURVES_REEXEC"] = "1"
    os.execv(sys.executable, [sys.executable] + sys.argv)

N_PREDICT = 48
WARMUP = 3
REPS = 5
CONCURRENCY = [1, 2, 4, 8, 16, 32, 64, 128, 256]
PROMPT = (
    "Summarize the trade-offs between reactive and proactive autoscaling "
    "for multi-tenant model serving, mentioning cost, latency, and fairness "
    "in your answer. Keep the answer factual and complete."
)
TIERS = {
    "small": ("Qwen/Qwen2.5-0.5B-Instruct", 1),
    "mid": ("Qwen/Qwen2.5-3B-Instruct", 1),
    "large": ("Qwen/Qwen2.5-7B-Instruct", 2),   # 15 GB fp16: both T4s
}
FIELDS = ["tier", "model", "tensor_parallel", "enforce_eager", "concurrency", "rep",
          "wall_s", "rps", "tokens_per_s", "error"]
# Version 1 (2026-12-21) ran every tier with CUDA graphs first; the small tier's
# engine died at concurrency 2 (as in the September probe), and a death after
# the first level is kept as a partial curve, not retried. Version 2 runs the
# small tier alone, eager mode only. Its rows are appended to version 1's.
RUN_TIERS = ["small"]
EAGER_MODES = (True,)


def sweep(tier: str, eager: bool) -> list[dict]:
    """One tier's curve, in this (child) process."""
    import torch
    from vllm import LLM, SamplingParams

    model, tp = TIERS[tier]
    llm = LLM(model=model, dtype="float16", tensor_parallel_size=tp,
              gpu_memory_utilization=0.85, max_model_len=2048,
              enforce_eager=eager, enable_prefix_caching=False,
              disable_log_stats=True)
    sp = SamplingParams(max_tokens=N_PREDICT, min_tokens=N_PREDICT, temperature=0.0)
    for _ in range(WARMUP):
        llm.generate([PROMPT], sp, use_tqdm=False)
    rows = []
    for c in CONCURRENCY:
        try:
            for rep in range(REPS):
                t0 = time.perf_counter()
                out = llm.generate([PROMPT] * c, sp, use_tqdm=False)
                wall = time.perf_counter() - t0
                produced = sum(len(o.outputs[0].token_ids) for o in out)
                rows.append({"tier": tier, "model": model, "tensor_parallel": tp,
                             "enforce_eager": eager, "concurrency": c, "rep": rep,
                             "wall_s": round(wall, 4), "rps": round(c / wall, 3),
                             "tokens_per_s": round(produced / wall, 1), "error": ""})
        except Exception as err:   # keep the levels already measured; stop this tier
            rows.append({"tier": tier, "model": model, "tensor_parallel": tp,
                         "enforce_eager": eager, "concurrency": c, "rep": "", "wall_s": "",
                         "rps": "", "tokens_per_s": "", "error": f"{type(err).__name__}: {err}"[:300]})
            print(f"  {tier} c={c} FAILED: {type(err).__name__}: {err}"[:300], flush=True)
            break
        med = statistics.median(r["wall_s"] for r in rows if r["concurrency"] == c)
        print(f"  {tier} c={c:4d}  median wall {med:7.3f} s  ->  {c / med:8.2f} rps", flush=True)
    del llm
    torch.cuda.empty_cache()
    return rows


def child(tier: str, eager: bool) -> int:
    rows = sweep(tier, eager)
    with open(f"curve_{tier}.json", "w") as f:
        json.dump(rows, f)
    return 0


def environment() -> dict:
    import torch
    import vllm
    smi = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                          "--format=csv,noheader"], capture_output=True, text=True)
    return {"vllm": vllm.__version__, "torch": torch.__version__,
            "cuda": torch.version.cuda, "python": sys.version.split()[0],
            "gpus": [line.strip() for line in smi.stdout.strip().splitlines()],
            "n_predict": N_PREDICT, "warmup": WARMUP, "reps": REPS,
            "concurrency": CONCURRENCY, "prefix_caching": False, "prompt": PROMPT}


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--child":
        tier, eager = sys.argv[2].split(":")
        return child(tier, eager == "1")
    try:
        env = environment()
    except Exception as err:   # vllm did not import: say so and stop
        print(f"vllm import fails after re-exec: {type(err).__name__}: {err}"[:300], flush=True)
        with open("serving_curves_failed.txt", "w") as f:
            f.write(f"{type(err).__name__}: {err}\n")
        return 1
    print(json.dumps(env, indent=1), flush=True)
    with open("environment.json", "w") as f:
        json.dump(env, f, indent=1)
    rows: list[dict] = []
    for tier in RUN_TIERS:
        done = False
        for eager in EAGER_MODES:
            print(f"\n=== {tier} (enforce_eager={eager}) ===", flush=True)
            proc = subprocess.run([sys.executable, sys.argv[0], "--child", f"{tier}:{int(eager)}"],
                                  env=os.environ.copy())
            if proc.returncode == 0 and os.path.exists(f"curve_{tier}.json"):
                with open(f"curve_{tier}.json") as f:
                    rows.extend(json.load(f))
                done = True
                break
            print(f"  {tier} child exited {proc.returncode}", flush=True)
        if not done:
            model, tp = TIERS[tier]
            rows.append({"tier": tier, "model": model, "tensor_parallel": tp, "enforce_eager": "",
                         "concurrency": "", "rep": "", "wall_s": "", "rps": "", "tokens_per_s": "",
                         "error": "engine failed with and without CUDA graphs (log above)"})
    with open("serving_curves.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print("\nwrote serving_curves.csv and environment.json", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
