"""The cost of a refused request: its blocks, its load, and what follows from the containers' counters."""

from __future__ import annotations

import http.client
import json
import socketserver
import subprocess
import threading
from pathlib import Path

import pytest

import refusal_cost as rc

IDLE = {app: 0.002 for app in rc.PATH_APPS}                 # seconds of processor time per second


def block(kind: str, requests: int, ms: dict[str, float], seconds: float = 40.0, status: dict | None = None) -> dict:
    """A block in which one request costs `ms` in each app, on top of what the apps use anyway."""
    cpu = {app: IDLE[app] * seconds + requests * ms.get(app, 0.0) / 1000 for app in rc.PATH_APPS}
    if status is None:
        status = {rc.EXPECTED[kind]: requests} if requests else {}
    return {"kind": kind, "seconds": seconds, "requests": requests, "status": status,
            "latency_ms": [2.0] * requests, "cpu_s": cpu}


BLOCKS = [block("idle", 0, {}), block("served", 30, {"llama-small": 2000.0, "ai-gateway": 1.0}, 90.0),
          block("refused", 2000, {"ai-gateway": 0.3, "postgres": 0.1}),
          block("read", 2000, {"control-plane": 0.5, "postgres": 0.3})]


def test_a_requests_cost_is_what_its_block_used_beyond_the_idle_rate():
    found = rc.costs(BLOCKS)
    assert rc.total(found["served"][0]) == pytest.approx(2001.0)
    assert found["refused"][0]["ai-gateway"] == pytest.approx(0.3) and rc.total(found["refused"][0]) == pytest.approx(0.4)
    assert rc.ratio(found, "refused", "read") == pytest.approx(0.5)


def test_the_nearer_plant_is_nearer_on_a_log_scale():
    assert [rc.nearer_plant(x) for x in (1e-4, 0.05, 0.22, 0.23, 1.0)] == ["light"] * 3 + ["full"] * 2


def test_a_block_with_other_answers_is_left_out_and_named():
    leaked = block("refused", 1999, {"ai-gateway": 0.3}, status={"200": 1, "429": 1999})
    text = rc.report([*BLOCKS, leaked])
    assert not rc.usable(leaked) and "other answers than the kind's own: refused." in text
    assert "**0.020%** of a served one's" in text and "the **light** plant" in text


def test_answers_from_the_cache_are_counted_apart():
    served = block("served", 28, {"llama-small": 2000.0}, 90.0, status={"200": 28, rc.HIT: 2})
    assert rc.usable(served) and not rc.usable({**served, "kind": "read"})
    assert "the cache answered, not counted: 2." in rc.report([*BLOCKS, served])


def test_the_schedule_changes_the_limiter_once_a_round_and_runs_back_and_forth():
    order = rc.schedule(2)
    limiter = [state for state, _ in order]
    assert sum(a != b for a, b in zip(limiter, limiter[1:])) == 2
    assert order[:5] == order[:4:-1] and order.count(("closed", "refused")) == 2
    assert all((kind == "refused") <= (state == "closed") for state, kind in order)


def test_the_open_loop_sends_what_it_was_asked_to_and_the_closed_loop_waits_for_answers():
    seen: list[int] = []
    answers = rc.open_loop(lambda n: seen.append(n) or "429", 4, 200.0, 0.2)
    assert sorted(seen) == list(range(40)) and {a.status for a in answers} == {"429"}
    seen.clear()
    both_at_work = threading.Barrier(2)

    def send(n: int) -> str:
        if n < 2:                                   # a worker's first request: no answer before the other has asked too
            both_at_work.wait(timeout=10)
        seen.append(n)
        return "200"
    rc.closed_loop(send, 2, 0.2)
    assert len(seen) == len(set(seen)) and {n % 2 for n in seen} == {0, 1}


def test_the_refused_blocks_end_within_the_limiters_minute():
    assert rc.SECONDS["refused"] <= 45 and rc.CLOSED["POLYFORGE_RATE_LIMIT_RPM"] == "1"
    served = iter(["200", "429"])
    assert rc.spend_the_token(lambda n: next(served)) == []
    with pytest.raises(RuntimeError, match="refuses nothing"):
        rc.spend_the_token(lambda n: "200")


def test_the_limiter_is_opened_again_when_a_block_fails(monkeypatch):
    states: list[str] = []
    monkeypatch.setattr(rc, "set_limiter", lambda limits: states.append(limits["POLYFORGE_RATE_LIMIT_RPM"]))
    monkeypatch.setattr(rc, "measure", lambda kind, drive: (_ for _ in ()).throw(RuntimeError("docker went away")))
    with pytest.raises(RuntimeError, match="went away"):
        rc.run_blocks({"idle": lambda: []}, lambda: None)
    assert states == ["1000000", "1000000"]


def test_the_open_limits_are_the_manifests():
    text = (rc.TESTBED / "k8s" / "base" / "gateway.yaml").read_text(encoding="utf-8")
    assert all(f'- name: {k}\n              value: "{v}"' in text for k, v in rc.OPEN.items())


def test_counters_are_read_per_container_and_none_may_be_missing(monkeypatch):
    def docker(out: str):
        return lambda *a, **k: subprocess.CompletedProcess(a, 0, out, "")
    monkeypatch.setattr(rc.subprocess, "run", docker("usage_usec 1500000\nusage_usec 250000\n"))
    assert rc.cpu_seconds(["a", "b"]) == {"a": 1.5, "b": 0.25}
    assert rc.by_app({"a": 1.0, "b": 0.0}, {"a": 1.5, "b": 0.25}, {"a": "postgres", "b": "postgres"})["postgres"] == 0.75
    with pytest.raises(RuntimeError, match="1 counters for 2"):
        monkeypatch.setattr(rc.subprocess, "run", docker("usage_usec 1500000\n"))
        rc.cpu_seconds(["a", "b"])


def test_only_running_containers_on_the_path_are_counted(monkeypatch):
    def pod(app: str, state: str, i: str) -> dict:
        return {"metadata": {"labels": {"app.kubernetes.io/name": app}},
                "status": {"containerStatuses": [{"containerID": f"containerd://{i}", "state": {state: {}}}]}}
    pods = {"items": [pod("ai-gateway", "running", "a"), pod("ai-gateway", "terminated", "b"),
                      pod("prometheus", "running", "c")]}
    monkeypatch.setattr(rc.run_cells, "kubectl", lambda *a: json.dumps(pods))
    assert rc.containers() == {"a": "ai-gateway"}


class OneAnswerPerConnection(socketserver.StreamRequestHandler):
    """Answers as if the connection stayed open, then closes it, as a server does after its idle time."""

    answers = True

    def handle(self) -> None:
        while self.rfile.readline() not in (b"\r\n", b""):
            pass
        if self.answers:
            self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")


class NoAnswer(OneAnswerPerConnection):
    answers = False


def asked(handler: type, times: int) -> list[str]:
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            send = rc.sender(server.server_address, "GET", "/", "key", lambda n: None)
            return [send(n) for n in range(times)]
        finally:
            server.shutdown()


def test_a_kept_connection_that_the_server_has_closed_is_opened_again():
    assert asked(OneAnswerPerConnection, 3) == ["200", "200", "200"]


def test_a_server_that_answers_nothing_is_not_asked_for_ever():
    with pytest.raises((http.client.RemoteDisconnected, ConnectionError)):
        asked(NoAnswer, 1)


def test_the_committed_report_follows_from_the_committed_blocks():
    folder = Path(rc.__file__).parent / "refusal_cost"
    record = json.loads((folder / "blocks.json").read_text(encoding="utf-8"))
    assert rc.report(record["blocks"]) == (folder / "REFUSAL_COST.md").read_text(encoding="utf-8")
    assert [b["kind"] for b in record["blocks"]] == [kind for _, kind in rc.schedule()]
    share = rc.ratio(rc.costs(record["blocks"]), "refused", "served")
    assert share < 0.001 and rc.nearer_plant(share) == "light"
