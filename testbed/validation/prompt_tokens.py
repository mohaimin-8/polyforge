"""How many tokens the model servers read for every prompt of a set of cells (programme 2, WP11c).

A prompt's length is known before its run, so a prediction may use it. The count is the server's own: the small tier's
pod applies its chat template to the turn (/apply-template) and splits the text (/tokenize). Both tiers are Qwen2.5
models with one tokenizer and one template. The output holds the prompt's row in WP6's vector cache and the number, no
text, so that predict_queue.py can be run again without the prompts.

    python prompt_tokens.py --schedules ../out/schedules_v3 --inputs inputs_v3 --out prompt_tokens_v3.csv.gz
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import cell_schedules as cs  # noqa: E402

SERVER = "http://127.0.0.1:30091"       # the small tier's port (testbed/k8s)
FIELDS = ("vector_row", "prompt_tokens")
Count = Callable[[str], int]


def ask(path: str, payload: Mapping, server: str = SERVER) -> dict:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(server + path, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:   # noqa: S310 (a fixed local address)
        return json.load(response)


def by_server(text: str) -> int:
    prompt = ask("/apply-template", {"messages": [{"role": "user", "content": text}]})["prompt"]
    return len(ask("/tokenize", {"content": prompt, "add_special": True, "parse_special": True})["tokens"])


def prompts_by_row(schedules: Path, inputs: Path) -> dict[int, str]:
    """vector_row -> prompt over every cell; refuses a table that is not its schedule's."""
    out: dict[int, str] = {}
    for path in sorted(schedules.glob("cell*/schedule.json")):
        requests = json.loads(path.read_text(encoding="utf-8"))["requests"]
        table = cs.read_table(inputs / f"{path.parent.name}.csv.gz")
        same = len(table) == len(requests) and all(
            r["seq"] == t["seq"] and len(r["prompt"].encode("utf-8")) == t["prompt_bytes"]
            for r, t in zip(requests, table))
        if not same:
            raise SystemExit(f"{path.parent.name}: the request table is not that of the schedule")
        out.update({t["vector_row"]: r["prompt"] for r, t in zip(requests, table)})
    return out


def count_all(prompts: Mapping[int, str], count: Count | None = None, at_once: int = 4) -> dict[int, int]:
    rows, count = sorted(prompts), count or by_server
    with ThreadPoolExecutor(at_once) as pool:
        return dict(zip(rows, pool.map(lambda row: count(prompts[row]), rows)))


def write(path: Path, tokens: Mapping[int, int]) -> None:
    """gzip with mtime 0, so the committed bytes depend on the content only."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerows([FIELDS, *sorted(tokens.items())])
    with path.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as f:
        f.write(buffer.getvalue().encode("utf-8"))


def read(path: Path) -> dict[int, int]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return {int(r["vector_row"]): int(r["prompt_tokens"]) for r in csv.DictReader(f)}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--schedules", type=Path, nargs="+", required=True, help="cell_schedules.py's --out")
    ap.add_argument("--inputs", type=Path, nargs="+", required=True, help="its --inputs, in the same order")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if len(args.schedules) != len(args.inputs):
        raise SystemExit("one folder of tables for each folder of schedules")
    prompts: dict[int, str] = {}
    for schedules, inputs in zip(args.schedules, args.inputs):
        prompts.update(prompts_by_row(schedules, inputs))
    tokens = count_all(prompts)
    write(args.out, tokens)
    print(f"{len(tokens)} prompts, {sum(tokens.values()) / len(tokens):.1f} tokens on average -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
