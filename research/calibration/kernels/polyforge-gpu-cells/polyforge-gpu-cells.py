"""WP19 step 2 on the free T4s: testbed/gpu/gpu_load.py, run at one commit of the public repository.

COMMIT and ARGS below are the only things a push changes. vLLM 0.9.2 still has the older engine that runs on these
cards; it wants Python 3.12, so it gets an environment of its own. The output folder is packed into one archive.
"""

import subprocess
import sys

REPO = "https://github.com/mohaimin-8/polyforge"
COMMIT = "@@COMMIT@@"
ARGS = ["loops"]
ENV, PYTHON = "/tmp/env", "/tmp/env/bin/python"


def run(*command: str, **more) -> None:
    print("$", " ".join(command), flush=True)
    subprocess.run(command, check=True, **more)


run(sys.executable, "-m", "pip", "install", "-q", "uv")
run("uv", "venv", "-q", "--python", "3.12", ENV)
run("uv", "pip", "install", "-q", "--python", PYTHON, "vllm==0.9.2", "transformers==4.53.2")
run("git", "clone", "-q", "--filter=blob:none", "--no-checkout", REPO, "/tmp/polyforge")
run("git", "-C", "/tmp/polyforge", "checkout", "-q", COMMIT)
try:
    run(PYTHON, "gpu_load.py", *ARGS, "--out", "/tmp/out", cwd="/tmp/polyforge/testbed/gpu")
finally:
    run("tar", "-czf", "/kaggle/working/out.tar.gz", "-C", "/tmp", "out")
