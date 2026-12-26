"""WP19 step 2 on the free T4s: testbed/gpu/gpu_load.py, run at one commit of the public repository.

COMMIT and ARGS below are the only things a push changes. The install recipe is polyforge-serving-curves' (vllm
0.11.0 and transformers 4.56.2 after removing the image's torch). The output folder is packed into one archive.
"""

import subprocess
import sys

REPO = "https://github.com/mohaimin-8/polyforge"
COMMIT = "@@COMMIT@@"
ARGS = ["loops"]


def run(*command: str, **more) -> None:
    print("$", " ".join(command), flush=True)
    subprocess.run(command, check=True, **more)


subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "-q", "torch", "torchvision", "torchaudio"],
               check=False)
run(sys.executable, "-m", "pip", "install", "-q", "vllm==0.11.0", "transformers==4.56.2")
run("git", "clone", "-q", "--filter=blob:none", "--no-checkout", REPO, "/tmp/polyforge")
run("git", "-C", "/tmp/polyforge", "checkout", "-q", COMMIT)
try:
    run(sys.executable, "gpu_load.py", *ARGS, "--out", "/tmp/out", cwd="/tmp/polyforge/testbed/gpu")
finally:
    run("tar", "-czf", "/kaggle/working/out.tar.gz", "-C", "/tmp", "out")
