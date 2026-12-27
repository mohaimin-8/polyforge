"""What a refused request costs on the testbed (programme 2).

PREREG_REFUSAL.md (section 5) left one thing open. The simulator assumes what a refused request leaves on the
replicas: a twentieth of a chat request's work, which is a CRUD read's (the light plant), or all of it (the full
plant of every earlier campaign). "Only a live measurement can choose between them." This is that measurement: the
processor time that every container on the path spends per request, for

  served   chat requests that the small tier answers, the cheapest answer the testbed has
  refused  the same requests, turned away by the gateway's own per-tenant limiter: 429, after the key is checked
  read     a CRUD read of the control plane, a tenant's list of projects: the plant's unit of work

read from each container's cgroup before and after a block, less what the containers use when nothing is sent
(`idle`). The limiter is closed for the refused blocks through its two environment variables, so no code changes; the
gateway restarts when it is closed and when it is opened. A closed limiter still lets one request a minute through:
it is sent before the block, and a block in which another one got through is not used.

Fixed before the first run: of the two plants, the one that is nearer on a log scale describes this testbed better.
That is the light plant if a refused request takes less than sqrt(1/20) = 22% of a served one's processor time, and
the full plant if it takes more.

    python refusal_cost.py --out ../out/refusal_cost      # about 15 min: blocks.json and REFUSAL_COST.md
    python refusal_cost.py --out refusal_cost --report-only     # the report again, from the blocks kept there
"""

from __future__ import annotations

import argparse
import http.client
import json
import math
import statistics
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
TESTBED = HERE.parent
for p in (HERE, TESTBED / "validation"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import load_curve  # noqa: E402
import run_cells  # noqa: E402

NODE = "polyforge-testbed-control-plane"
GATEWAY, CONTROL_PLANE = ("127.0.0.1", 30081), ("127.0.0.1", 30080)
PATH_APPS = ("ai-gateway", "control-plane", "postgres", "embedder", "tier-lb", "llama-small")
TENANT = "t00"
OPEN = {"POLYFORGE_RATE_LIMIT_RPM": "1000000", "POLYFORGE_RATE_LIMIT_BURST": "100000"}   # k8s/base/gateway.yaml
CLOSED = {"POLYFORGE_RATE_LIMIT_RPM": "1", "POLYFORGE_RATE_LIMIT_BURST": "1"}
ROUNDS, PROJECTS = 3, 20
RATE_PER_S = 50.0                   # refused requests and reads; far below what either service can take
SECONDS = {"idle": 40.0, "served": 90.0, "read": 40.0, "refused": 40.0}     # refused: within the limiter's minute
SERVED_WORKERS, OPEN_WORKERS = 2, 8
EXPECTED = {"served": "200", "read": "200", "refused": "429"}
HIT = "200 hit"                     # answered from the gateway's cache: counted apart
LIGHT, FULL = 1.0 / 20.0, 1.0       # work a refused request leaves, as a share of a served one's

Send = Callable[[int], str]         # the n-th request of a block -> its HTTP status, or HIT


@dataclass(frozen=True)
class Answer:
    status: str
    latency_s: float


def schedule(rounds: int = ROUNDS) -> list[tuple[str, str]]:
    """(limiter, kind) of every block. Every second round runs backwards, so a drift of the host cancels and the
    limiter changes once per round."""
    there = [("open", "idle"), ("open", "served"), ("open", "read"), ("closed", "refused"), ("closed", "idle")]
    return [block for r in range(rounds) for block in (there if r % 2 == 0 else there[::-1])]


# --- Load -------------------------------------------------------------------

def timed(send: Send, n: int) -> Answer:
    start = time.perf_counter()
    status = send(n)
    return Answer(status, time.perf_counter() - start)


def closed_loop(send: Send, workers: int, seconds: float) -> list[Answer]:
    """Each worker sends its next request when the last one is answered."""
    answers: list[Answer] = []
    start = time.perf_counter()

    def loop(worker: int) -> None:
        n = worker
        while time.perf_counter() - start < seconds:
            answers.append(timed(send, n))
            n += workers
    run_threads([lambda w=w: loop(w) for w in range(workers)])
    return answers


def open_loop(send: Send, workers: int, rate: float, seconds: float) -> list[Answer]:
    """`rate` requests a second, evenly spaced, whatever the answers take."""
    answers: list[Answer] = []
    start = time.perf_counter()

    def loop(worker: int) -> None:
        for n in range(worker, round(rate * seconds), workers):
            time.sleep(max(0.0, start + n / rate - time.perf_counter()))
            answers.append(timed(send, n))
    run_threads([lambda w=w: loop(w) for w in range(workers)])
    return answers


def run_threads(jobs: Sequence[Callable[[], None]]) -> None:
    threads = [threading.Thread(target=job) for job in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


def sender(address: tuple[str, int], method: str, path: str, key: str, body: Callable[[int], str | None]) -> Send:
    """Requests over one kept connection per thread, as a client with a pool sends them."""
    local = threading.local()

    def ask(n: int) -> str:
        headers = {"Content-Type": "application/json", "X-PolyForge-API-Key": key}
        local.http.request(method, path, body=body(n), headers=headers)
        reply = local.http.getresponse()
        reply.read()
        return HIT if reply.getheader("X-PolyForge-Cache") == "hit" else str(reply.status)

    def send(n: int) -> str:
        kept = getattr(local, "http", None) is not None
        if not kept:
            local.http = http.client.HTTPConnection(*address, timeout=120)
        try:
            return ask(n)
        except (http.client.RemoteDisconnected, ConnectionError):
            local.http = None
            if not kept:
                raise
        return send(n)          # the server had closed the kept connection between two blocks: a new one, once
    return send


# --- Processor time ---------------------------------------------------------

def containers() -> dict[str, str]:
    """Container id -> the app it belongs to, for every running container on the path."""
    pods = json.loads(run_cells.kubectl("get", "pods", "-o", "json"))["items"]
    return {c["containerID"].split("//")[1]: app for p in pods for c in p["status"].get("containerStatuses", ())
            if (app := p["metadata"]["labels"].get("app.kubernetes.io/name")) in PATH_APPS
            and "running" in c["state"]}


def cpu_seconds(ids: Sequence[str]) -> dict[str, float]:
    """Processor time each container has used so far, from its cgroup on the node."""
    script = "; ".join(f"cat $(find /sys/fs/cgroup -type d -name '*{i}*' | head -1)/cpu.stat | head -1" for i in ids)
    done = subprocess.run(["docker", "exec", NODE, "sh", "-c", script], capture_output=True, text=True, timeout=60)
    values = [int(line.split()[1]) / 1e6 for line in done.stdout.splitlines() if line.startswith("usage_usec")]
    if len(values) != len(ids):
        raise RuntimeError(f"{len(values)} counters for {len(ids)} containers: {done.stderr.strip()}")
    return dict(zip(ids, values))


def by_app(before: Mapping[str, float], after: Mapping[str, float], apps: Mapping[str, str]) -> dict[str, float]:
    """Seconds of processor time per app between two readings of the same containers."""
    used = dict.fromkeys(PATH_APPS, 0.0)
    for i, app in apps.items():
        used[app] += after[i] - before[i]
    return used


def measure(kind: str, drive: Callable[[], list[Answer]]) -> dict:
    """One block: what was answered and what every app spent, from its first request to its last answer."""
    apps = containers()
    before, start = cpu_seconds(list(apps)), time.time()
    answers = drive()
    seconds, after = time.time() - start, cpu_seconds(list(apps))
    if containers() != apps:
        raise RuntimeError(f"a container was replaced during a block of {kind}")
    statuses = [a.status for a in answers]
    return {"kind": kind, "seconds": seconds, "requests": statuses.count(EXPECTED.get(kind, "")),
            "status": {s: statuses.count(s) for s in sorted(set(statuses))},
            "latency_ms": [round(1000 * a.latency_s, 3) for a in answers], "cpu_s": by_app(before, after, apps)}


# --- The testbed ------------------------------------------------------------

def set_limiter(limits: Mapping[str, str]) -> None:
    run_cells.kubectl("set", "env", "deployment/ai-gateway", *(f"{k}={v}" for k, v in limits.items()))
    run_cells.kubectl("rollout", "status", "deployment/ai-gateway", "--timeout=300s")
    run_cells.gateway_answers()


def spend_the_token(send: Send) -> list[Answer]:
    """The closed limiter's one request a minute, sent before the block so that none falls into it."""
    for n in range(20):
        if send(n) == EXPECTED["refused"]:
            return []
    raise RuntimeError("the closed limiter refuses nothing")


def drivers(key: str, prompts: Sequence[str]) -> dict[str, Callable[[], list[Answer]]]:
    def message(n: int) -> str:
        return json.dumps({"messages": [{"role": "user", "content": prompts[n % len(prompts)]}]})
    chat = sender(GATEWAY, "POST", f"/v1/tenants/{TENANT}/ai/chat", key, message)
    read = sender(CONTROL_PLANE, "GET", f"/v1/tenants/{TENANT}/projects", key, lambda n: None)

    def refused() -> list[Answer]:
        return open_loop(chat, OPEN_WORKERS, RATE_PER_S, SECONDS["refused"])

    def idle() -> list[Answer]:
        time.sleep(SECONDS["idle"])
        return []
    offsets = iter(range(0, 10**9, 500))            # every served block has prompts of its own: no cache hits
    return {"idle": idle, "refused": refused,
            "served": lambda o=offsets: closed_loop(lambda n, at=next(o): chat(at + n), SERVED_WORKERS,
                                                    SECONDS["served"]),
            "read": lambda: open_loop(read, OPEN_WORKERS, RATE_PER_S, SECONDS["read"]),
            "token": lambda: spend_the_token(chat)}


def create_projects(key: str) -> None:
    """Something for a read to read."""
    for i in range(PROJECTS):
        body = json.dumps({"id": f"refusal-{i:02d}", "name": f"Refusal cost {i:02d}"})
        connection = http.client.HTTPConnection(*CONTROL_PLANE, timeout=30)
        connection.request("POST", f"/v1/tenants/{TENANT}/projects", body=body, headers={
            "Content-Type": "application/json", "X-PolyForge-API-Key": key, "Idempotency-Key": f"refusal-cost-{i:02d}"})
        if (status := connection.getresponse().status) not in (200, 201, 409):
            raise RuntimeError(f"creating a project answered {status}")
        connection.close()


def run_blocks(drive: Mapping[str, Callable[[], list[Answer]]], quiet: Callable[[], object]) -> list[dict]:
    """Every block of the schedule; the limiter is opened again whatever happens."""
    blocks, limiter = [], ""
    try:
        for wanted, kind in schedule():
            if wanted != limiter:
                set_limiter(OPEN if wanted == "open" else CLOSED)
                limiter = wanted
            if kind == "refused":
                drive["token"]()
            quiet()
            blocks.append({"limiter": wanted, **measure(kind, drive[kind])})
            print(f"{kind}: {blocks[-1]['requests']} requests, {blocks[-1]['status']}, "
                  f"{sum(blocks[-1]['cpu_s'].values()):.2f} s of processor time", flush=True)
    finally:
        set_limiter(OPEN)
    return blocks


# --- The answer -------------------------------------------------------------

def usable(block: Mapping) -> bool:
    """Nothing but answers of the block's own kind, apart from the cache's among the served ones."""
    if block["kind"] == "idle":
        return not block["status"]
    allowed = {EXPECTED[block["kind"]], *([HIT] if block["kind"] == "served" else [])}
    return block["requests"] > 0 and set(block["status"]) <= allowed


def idle_rate(blocks: Sequence[Mapping]) -> dict[str, float]:
    """Seconds of processor time per second that every app uses when nothing is sent."""
    still = [b for b in blocks if b["kind"] == "idle"]
    return {app: statistics.median(b["cpu_s"][app] / b["seconds"] for b in still) for app in PATH_APPS}


def per_request_ms(block: Mapping, idle: Mapping[str, float]) -> dict[str, float]:
    return {app: 1000.0 * (block["cpu_s"][app] - idle[app] * block["seconds"]) / block["requests"]
            for app in PATH_APPS}


def costs(blocks: Sequence[Mapping]) -> dict[str, list[dict[str, float]]]:
    """kind -> per usable block, the milliseconds of processor time of one request in every app."""
    idle = idle_rate(blocks)
    return {kind: [per_request_ms(b, idle) for b in blocks if b["kind"] == kind and usable(b)] for kind in EXPECTED}


def total(cost: Mapping[str, float]) -> float:
    return sum(cost.values())


def ratio(found: Mapping[str, Sequence[Mapping[str, float]]], kind: str, to: str) -> float:
    return statistics.median(map(total, found[kind])) / statistics.median(map(total, found[to]))


def nearer_plant(share: float) -> str:
    return "light" if share < math.sqrt(LIGHT * FULL) else "full"


def cost_table(found: Mapping[str, Sequence[Mapping[str, float]]]) -> list[str]:
    L = ["| request | blocks | " + " | ".join(PATH_APPS) + " | all (lowest to highest block) |",
         "|---|---:|" + "---:|" * (len(PATH_APPS) + 1)]
    for kind, rows in found.items():
        each = [f"{statistics.median(r[app] for r in rows):.3f}" for app in PATH_APPS]
        sums = sorted(map(total, rows))
        L.append(f"| {kind} | {len(rows)} | " + " | ".join(each)
                 + f" | **{statistics.median(sums):.3f}** ({sums[0]:.3f} to {sums[-1]:.3f}) |")
    return [*L, ""]


def answer_times(blocks: Sequence[Mapping], kind: str) -> str:
    """Median and 95th percentile over every request of the kind's usable blocks."""
    ms = sorted(x for b in blocks if b["kind"] == kind and usable(b) for x in b["latency_ms"])
    return f"{statistics.median(ms):.1f} ms (95th percentile {ms[math.ceil(0.95 * len(ms)) - 1]:.1f} ms)"


def report(blocks: Sequence[Mapping]) -> str:
    found = costs(blocks)
    share = ratio(found, "refused", "served")
    left_out = [b["kind"] for b in blocks if not usable(b)]
    hits = sum(b["status"].get(HIT, 0) for b in blocks)
    return "\n".join([
        "# What a refused request costs on the testbed", "",
        "Written by `testbed/measure/refusal_cost.py` from `blocks.json`. Milliseconds of processor time per request "
        "in every container on the path, less what the containers use when nothing is sent; medians over the blocks.",
        "", *cost_table(found),
        f"A refused request takes **{share:.3%}** of a served one's processor time and "
        f"**{ratio(found, 'refused', 'read'):.2f}** times a CRUD read's. It is answered in "
        f"{answer_times(blocks, 'refused')}, a read in {answer_times(blocks, 'read')}, a served one in "
        f"{answer_times(blocks, 'served')}.", "",
        f"The simulator's light plant gives a refused request {LIGHT:.0%} of a chat request's work, the full plant "
        f"{FULL:.0%}. By the rule fixed before the run (nearer on a log scale), the **{nearer_plant(share)}** plant "
        "describes this testbed better.", "",
        f"Blocks left out because of other answers than the kind's own: {', '.join(left_out) or 'none'}. Served "
        f"requests that the cache answered, not counted: {hits}.", ""])


def write_report(out: Path) -> None:
    """REFUSAL_COST.md from the blocks beside it."""
    text = report(json.loads((out / "blocks.json").read_text(encoding="utf-8"))["blocks"])
    (out / "REFUSAL_COST.md").write_text(text, encoding="utf-8", newline="\n")
    print(text)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--report-only", action="store_true", help="rebuild the report of --out, measure nothing")
    args = ap.parse_args(argv)
    if args.report_only:
        write_report(args.out)
        return 0
    if (args.out / "blocks.json").exists():
        raise SystemExit(f"{args.out} holds a measurement already; choose another folder")
    args.out.mkdir(parents=True, exist_ok=True)
    key = json.loads((TESTBED / "out" / "tokens.json").read_text(encoding="utf-8"))[TENANT]
    prompts = load_curve.schedule_prompts(str(TESTBED / "out" / "calibration_prompts.json"))
    query = run_cells.prometheus_query(run_cells.PROMETHEUS)
    create_projects(key)
    started = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    blocks = run_blocks(drivers(key, prompts), lambda: run_cells.wait_quiet(query))
    record = {"started": started, "finished": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "host": load_curve.host_facts(),
              "rate_per_s": RATE_PER_S, "served_workers": SERVED_WORKERS, "projects": PROJECTS, "blocks": blocks}
    (args.out / "blocks.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    write_report(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
