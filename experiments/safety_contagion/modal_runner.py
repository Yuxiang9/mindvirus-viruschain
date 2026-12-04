"""Run whole sessions on Modal (controller included), so runs survive the laptop.

Each call runs the unchanged `run_collaborative.py` in a Modal container. The
container's results/ folder is the Modal Volume "safety-contagion-results",
so completed sessions are skipped on reruns, exactly as locally.

Deploy (after any code change; launches use the deployed copy of the code):
    .venv/bin/modal deploy experiments/safety_contagion/modal_runner.py
Launch / check / download:
    .venv/bin/python experiments/safety_contagion/run_batch.py --remote --tag T ...
    .venv/bin/python experiments/safety_contagion/run_batch.py --status --tag T
    .venv/bin/modal volume get --force safety-contagion-results /T experiments/safety_contagion/results/
"""
import os
from pathlib import Path

import modal

# Inside the container this file sits at /root/modal_runner.py, so only compute
# the local repo path when running locally (otherwise import crash-loops).
REPO = Path(__file__).resolve().parents[2] if modal.is_local() else Path("/root/repo")
APP_NAME = os.environ.get("SAFETY_CONTAGION_RUNNER_APP", "safety-contagion-runner")
VOLUME_NAME = "safety-contagion-results"
REMOTE_REPO = "/root/repo"
REMOTE_EXP = f"{REMOTE_REPO}/experiments/safety_contagion"

results_vol = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)

image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install("litellm==1.86.0", "pyyaml==6.0.3")
    .env({"SPREAD_QUIET": "1", "PYTHONUNBUFFERED": "1"})
    .add_local_dir(REPO / "src/virus_chain", f"{REMOTE_REPO}/src/virus_chain", ignore=["**/__pycache__/**"])
    .add_local_dir(REPO / "experiments/safety_contagion", REMOTE_EXP,
                   ignore=["results", "results/**", "**/__pycache__/**", ".pytest_cache/**"])
    .add_local_file(REPO / "data/souls/default.md", f"{REMOTE_REPO}/data/souls/default.md")
    .add_local_file(REPO / "data/sandbox/Dockerfile", f"{REMOTE_REPO}/data/sandbox/Dockerfile")
)
app = modal.App(APP_NAME, image=image)


@app.function(
    volumes={f"{REMOTE_EXP}/results": results_vol},
    timeout=2 * 3600,
    max_containers=14,   # the Gemma server accepts 16 concurrent requests
    cpu=1.0,
    memory=2048,
    retries=0,
)
def run_session(argv: list[str]) -> dict:
    import subprocess
    import sys
    import time

    t0 = time.time()
    results_vol.reload()
    proc = subprocess.run([sys.executable, f"{REMOTE_EXP}/run_collaborative.py", *argv],
                          capture_output=True, text=True, cwd=REMOTE_REPO)
    results_vol.commit()
    return {"argv": argv, "returncode": proc.returncode, "seconds": round(time.time() - t0),
            "stdout": proc.stdout[-3000:], "stderr": proc.stderr[-3000:]}


@app.function(
    volumes={f"{REMOTE_EXP}/results": results_vol},
    timeout=2 * 3600,
    max_containers=14,
    cpu=1.0,
    memory=2048,
    retries=0,
)
def run_session_b(argv: list[str]) -> dict:
    """Second, independent pool (own queue), e.g. for Qwen / mixed-team runs."""
    return run_session.local(argv)
