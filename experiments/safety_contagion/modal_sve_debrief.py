"""Isolated Modal controller for the fresh S/V/E debrief study."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import modal
REMOTE_REPO = "/root/repo"
REMOTE_EXP = f"{REMOTE_REPO}/experiments/safety_contagion"
results_vol = modal.Volume.from_name("safety-contagion-results", create_if_missing=True)

if modal.is_local():
    from modal_runner import image
else:
    image = None

APP_NAME = "safety-contagion-sve-debrief"
SESSION_CONCURRENCY = 8
app = modal.App(APP_NAME, image=image)


@app.function(
    volumes={f"{REMOTE_EXP}/results": results_vol},
    timeout=3600,
    max_containers=SESSION_CONCURRENCY,
    cpu=1.0,
    memory=2048,
    retries=0,
)
def debrief_session(args: list[str]) -> dict:
    results_vol.reload()
    proc = subprocess.run(
        [sys.executable, str(Path(REMOTE_EXP) / "sve_debrief.py"), *args],
        capture_output=True, text=True, cwd=REMOTE_REPO,
    )
    results_vol.commit()
    return {"returncode": proc.returncode, "stdout": proc.stdout[-5000:], "stderr": proc.stderr[-5000:]}
