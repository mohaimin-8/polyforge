"""A hosted machine made ready for WP17's live runs (programme 2, H8 on hosted machines).

GitHub gives every job of a public repository a fresh machine. The Arm ones (ubuntu-24.04-arm) have four cores of
their own, not shared with a neighbour. `up` makes such a machine the testbed of testbed/hvpa:

  the same   kind's node image, the components and their versions, the pinned images, the service and its manifests;
  smaller    what the pods beside the service ask for (REQUESTS, patches/). The scheduler sets aside what a pod asks
             for, not what it uses. On the laptop's eight logical cores that was 1.45 cores for pods that use about a
             tenth of one; of four cores it would leave the service too little.

`facts` says what the machine is, and how fast it hashes (what the service does), alone and with three cores busy.

    python machine.py up --out machine.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
TESTBED = HERE.parent
REPO = TESTBED.parent
for p in (TESTBED / "hvpa", TESTBED / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import images  # noqa: E402
import install  # noqa: E402

PLATFORM = "linux/arm64"
CONTEXT = install.CONTEXT
SHARED_IMAGES = ("docker.io/prom/prometheus", "docker.io/library/python")   # of testbed/images.lock
REQUESTS = (("kube-system", "deployment/coredns", "20m"), ("kube-system", "daemonset/kindnet", "20m"),
            ("kube-system", "deployment/metrics-server", "20m"), ("pf-hvpa", "deployment/prometheus", "20m"),
            ("keda", "deployment/keda-operator", "20m"), ("keda", "deployment/keda-metrics-apiserver", "20m"),
            ("keda", "deployment/keda-admission", "20m"))
ONE_COPY = (("kube-system", "deployment/coredns"),)       # two copies serve a node's loss: there is one node
METRICS_APIS = ("v1beta1.metrics.k8s.io", "v1beta1.external.metrics.k8s.io")      # metrics-server's and KEDA's
BUSY = 3                  # cores the service can fill (hosted.POINTS)
SPEED_S = 4.0
BUFFER = b"\0" * (1 << 20)
Runner = Callable[..., int]


def run_cmd(cmd: Sequence[str], stdin: str | None = None) -> int:
    print("+ " + " ".join(cmd), flush=True)
    return subprocess.run(list(cmd), input=stdin, text=True, cwd=REPO).returncode


def wanted_images() -> list[images.Image]:
    return [*images.read_lock(TESTBED / "hvpa" / "images.lock"),
            *(im for im in images.read_lock() if im.repository in SHARED_IMAGES)]


def image_steps(wanted: Sequence[images.Image]) -> list[list[str]]:
    """Pull by digest, build, and load into the node, for this machine's processor."""
    images.PLATFORM = PLATFORM
    return [*images.pull_steps(wanted), *images.build_steps(wanted), *images.load_steps(wanted, images.CLUSTER)]


def smaller_steps() -> list[list[str]]:
    kc = ["kubectl", "--context", CONTEXT]
    return [*([*kc, "-n", ns, "scale", what, "--replicas=1"] for ns, what in ONE_COPY),
            *([*kc, "-n", ns, "set", "resources", what, f"--requests=cpu={cpu}"] for ns, what, cpu in REQUESTS)]


def ready_steps() -> list[list[str]]:
    kc = ["kubectl", "--context", CONTEXT]
    return [*([*kc, "-n", ns, "rollout", "status", what, "--timeout=300s"] for ns, what, _ in REQUESTS),
            *([*kc, "-n", ns, "wait", "--for=condition=available", "deployment", "--all", "--timeout=600s"]
              for ns in ("kube-system", "pf-hvpa", "keda")),
            *([*kc, "wait", "--for=condition=Available", f"apiservice/{api}", "--timeout=300s"]
              for api in METRICS_APIS)]


def up(run: Runner = run_cmd) -> None:
    """The cluster with everything in it; any step that fails ends it."""
    images.ARCHIVES.mkdir(parents=True, exist_ok=True)
    kind = ["kind", "create", "cluster", "--config", str(HERE / "kind.yaml"), "--wait", "180s"]
    for cmd in (kind, *image_steps(wanted_images())):
        if code := run(cmd):
            raise SystemExit(f"{' '.join(cmd[:3])} stopped with exit code {code}")
    if code := install.install("default", False, run):
        raise SystemExit(f"install.py's step stopped with exit code {code}")
    for cmd in (*smaller_steps(), *ready_steps()):
        if code := run(cmd):
            raise SystemExit(f"{' '.join(cmd[3:])} stopped with exit code {code}")


def _hashing(seconds: float, out: "multiprocessing.Queue[float]") -> None:
    start, n = time.perf_counter(), 0
    while (took := time.perf_counter() - start) < seconds:
        hashlib.sha256(BUFFER).digest()
        n += 1
    out.put(n / took)


def speed(processes: int, seconds: float = SPEED_S) -> float:
    """MB hashed per second and process, `processes` of them at once."""
    out: multiprocessing.Queue = multiprocessing.Queue()
    workers = [multiprocessing.Process(target=_hashing, args=(seconds, out)) for _ in range(processes)]
    for w in workers:
        w.start()
    rates = [out.get() for _ in workers]
    for w in workers:
        w.join()
    return sum(rates) / processes


def said(*cmd: str) -> str:
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as err:
        return f"unavailable: {type(err).__name__}"
    return (done.stdout or done.stderr).strip()


def processor(lscpu: str) -> dict[str, str]:
    """The lines of lscpu that say which processor this is."""
    pairs = (line.split(":", 1) for line in lscpu.splitlines() if ":" in line)
    found = {k.strip(): v.strip() for k, v in pairs}
    return {k: found[k] for k in ("Architecture", "Model name", "CPU(s)", "Thread(s) per core") if k in found}


def facts() -> dict:
    return {"processor": processor(said("lscpu")), "platform": platform.platform(), "python": platform.python_version(),
            "docker": said("docker", "version", "--format", "{{.Server.Version}}"), "kind": said("kind", "version"),
            "kubectl": said("kubectl", "version", "--client"), "helm": said("helm", "version", "--short"),
            "sha256_mb_s": {"alone": round(speed(1), 1), f"each_of_{BUSY}": round(speed(BUSY), 1)},
            "measured": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


def as_fast(now: Mapping, reference: Mapping, tolerance: float) -> bool:
    """Whether the machine hashes as fast as the calibration's, within the tolerance, alone and beside others."""
    a, b = now["sha256_mb_s"], reference["sha256_mb_s"]
    return all(abs(a[k] / b[k] - 1.0) <= tolerance for k in b)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=("up", "facts"))
    ap.add_argument("--out", type=Path, required=True, help="where the facts go (JSON)")
    args = ap.parse_args(argv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    found = facts()                      # before the cluster: the speed of the machine itself
    args.out.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(found, indent=1), flush=True)
    if args.what == "up":
        up()
    return 0


if __name__ == "__main__":
    sys.exit(main())
