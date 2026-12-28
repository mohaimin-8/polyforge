"""WP11c's runs, started and after every stop of the laptop started again by the same command (programme 2).

wp11c.py keeps the finished runs and repeats the one that a stop has cut. What a stop leaves behind is put right here
first, with the helpers of testbed/hvpa/main_guard.py: the clock's limit, which outlives a power cut, is lifted;
Docker and the cluster's node are started if they are down; and nothing is measured until every deployment of the
testbed has been up for five minutes, since a machine that has just booted is busy. A second start while the first
one runs does nothing.

    python resume_cells.py          # resume_cells.cmd: outside the session, the laptop kept awake
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Mapping, Sequence

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "hvpa"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import host_clock  # noqa: E402
import main_guard  # noqa: E402

NAMESPACE = main_guard.LLM_TESTBED
SET_BY_A_RUN = {"llama-small", "llama-mid"}         # run_cells.py sets the pools and waits for them
LOCK = HERE.parent / "out" / "validation_v3" / "resume.lock"


def reasons(deployments: Sequence[Mapping], on_mains: bool | None) -> list[str]:
    """Why no run should start now (empty: it may)."""
    out = ["the laptop is on battery"] if on_mains is False else []
    for d in deployments:
        name, want = d["metadata"]["name"], d["spec"].get("replicas", 1)
        have = d.get("status", {}).get("availableReplicas", 0)
        if name not in SET_BY_A_RUN and (want == 0 or have < want):
            out.append(f"{name} has {have} of {max(want, 1)} pods available")
    return out


def check() -> list[str]:
    """reasons() on the testbed and the laptop as they are."""
    try:
        found = main_guard.live.kubectl("-n", NAMESPACE, "get", "deployments", "-o", "json", timeout=60)
        deployments = json.loads(found)["items"]
    except Exception:  # whatever kubectl's trouble is, the cluster is not usable: wait_ready goes on asking
        return [main_guard.DOWN]
    return reasons(deployments, main_guard.live.on_ac_power())


def main() -> int:
    with main_guard.single_instance(LOCK):
        host_clock.set_limit(host_clock.NO_LIMIT)
        main_guard.wait_ready(check, main_guard.revive, settle=True)
        return subprocess.call([sys.executable, "-u", str(HERE / "wp11c.py"), "run"], cwd=HERE)


if __name__ == "__main__":
    sys.exit(main())
