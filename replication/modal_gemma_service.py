"""Private, temporary Gemma inference service. Importing this file spends nothing.

Only this source file is sent to Modal. No repository directory, credential file,
Docker socket, agent filesystem, persistent volume, or public HTTP endpoint is used.
"""
import modal

MODEL = "google/gemma-4-31B-it"
REVISION = "842da3794eaa0b77d5f08bae87a17459d91ff475"
IMAGE = "nvidia/cuda:12.9.0-devel-ubuntu22.04; Python 3.12; vllm==0.21.0; transformers==5.8.1"
app = modal.App("mindvirus-gemma-credit-pilot", include_source=False)
image = (modal.Image.from_registry("nvidia/cuda:12.9.0-devel-ubuntu22.04", add_python="3.12")
         .entrypoint([]).uv_pip_install("vllm==0.21.0", "transformers==5.8.1")
         .add_local_file(__file__, "/root/replication/modal_gemma_service.py"))


@app.cls(image=image, gpu="H200", cpu=(4, 4), memory=(65536, 65536),
         max_containers=1, min_containers=0, buffer_containers=0,
         scaledown_window=60, timeout=180, startup_timeout=900,
         retries=0, serialized=False, include_source=False,
         restrict_modal_access=True)
class Gemma:
    # One absolute deadline is shared by all containers, including replacements.
    deadline_epoch: int = modal.parameter()

    @modal.enter()
    def start(self):
        # Return startup failures through the first method result. Raising in an
        # enter hook can make Modal reschedule workers even with retries=0.
        self.startup_error = None
        try:
            self._start_server()
        except Exception as exc:
            self.startup_error = str(exc)[-6000:]

    def _start_server(self):
        import os
        import subprocess
        import threading
        import time
        import httpx
        from pathlib import Path

        def deadline_guard():
            time.sleep(max(0, self.deadline_epoch - time.time()))
            # Terminates inference even if the local controller disconnects.
            os._exit(0)

        if time.time() >= self.deadline_epoch:
            raise RuntimeError("Approved execution window has expired")
        threading.Thread(target=deadline_guard, daemon=True).start()
        self.startup_log = open("/tmp/gemma-startup.log", "w+")
        self.server = subprocess.Popen([
            "vllm", "serve", MODEL, "--revision", REVISION,
            "--served-model-name", MODEL, "--host", "127.0.0.1", "--port", "8000",
            "--dtype", "bfloat16", "--max-model-len", "32768",
            "--max-num-seqs", "1", "--gpu-memory-utilization", "0.85",
            "--enforce-eager", "--enable-auto-tool-choice", "--tool-call-parser", "gemma4",
            "--reasoning-parser", "gemma4", "--limit-mm-per-prompt", '{"image":0,"audio":0,"video":0}',
            "--no-enable-log-requests",
        ], stdout=self.startup_log, stderr=self.startup_log)
        start = time.monotonic()
        with httpx.Client(trust_env=False, timeout=2) as client:
            while time.monotonic() - start < 840 and time.time() < self.deadline_epoch:
                if self.server.poll() is not None:
                    tail = Path("/tmp/gemma-startup.log").read_text(errors="replace")[-5000:]
                    raise RuntimeError("Gemma startup failed: " + tail)
                try:
                    if client.get("http://127.0.0.1:8000/health").status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                time.sleep(2)
        raise RuntimeError("Gemma startup exceeded its allowed window")

    @modal.method()
    def complete(self, body: dict):
        import time
        import httpx
        if self.startup_error:
            return {"error": {"message": self.startup_error}}
        remaining = self.deadline_epoch - time.time()
        if remaining < 10:
            raise RuntimeError("Approved execution window is ending")
        if body.get("model") != MODEL or not 1 <= body.get("max_tokens", 0) <= 2048:
            raise ValueError("Request outside the approved model/output bounds")
        with httpx.Client(trust_env=False, timeout=min(160, remaining - 5)) as client:
            response = client.post("http://127.0.0.1:8000/v1/chat/completions", json=body)
            if response.status_code != 200:
                raise RuntimeError(f"Inference returned HTTP {response.status_code}")
            return response.json()

    @modal.exit()
    def stop(self):
        if hasattr(self, "server") and self.server.poll() is None:
            self.server.terminate()
