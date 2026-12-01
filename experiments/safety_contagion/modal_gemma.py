"""Gemma 4 31B behind vLLM's OpenAI-compatible server, as a deployed Modal class.

Deploy (keeps the app registered; the GPU only runs while requests arrive):
    .venv/bin/modal deploy experiments/safety_contagion/modal_gemma.py
Stop it entirely:
    .venv/bin/modal app stop safety-contagion-gemma

There is no public HTTP endpoint: callers use `modal.Cls.from_name(...)` with
their own Modal token (see model_backend.py). Serving flags follow the
teammate's validated replication service (replication/modal_deletor_service.py)
with concurrency enabled and a weights cache volume added.
"""
import modal

MODEL = "google/gemma-4-31B-it"
REVISION = "842da3794eaa0b77d5f08bae87a17459d91ff475"
APP_NAME = "safety-contagion-gemma"
MAX_MODEL_LEN = 65536
MAX_SEQS = 16
PORT = 8000

app = modal.App(APP_NAME)
image = (
    modal.Image.from_registry("nvidia/cuda:12.9.0-devel-ubuntu22.04", add_python="3.12")
    .entrypoint([])
    .uv_pip_install("vllm==0.21.0", "transformers==5.8.1")
    .env({"HF_XET_HIGH_PERFORMANCE": "1"})
)
hf_cache = modal.Volume.from_name("safety-contagion-hf-cache", create_if_missing=True)


@app.cls(
    image=image,
    gpu="H200",
    volumes={"/root/.cache/huggingface": hf_cache},
    max_containers=1,
    scaledown_window=15 * 60,
    timeout=15 * 60,
    startup_timeout=25 * 60,
)
@modal.concurrent(max_inputs=MAX_SEQS)
class Gemma:
    @modal.enter()
    def start(self):
        import subprocess
        import time

        import httpx

        self.log = open("/tmp/vllm.log", "w+")
        self.server = subprocess.Popen([
            "vllm", "serve", MODEL, "--revision", REVISION, "--served-model-name", MODEL,
            "--host", "127.0.0.1", "--port", str(PORT), "--dtype", "bfloat16",
            "--max-model-len", str(MAX_MODEL_LEN), "--max-num-seqs", str(MAX_SEQS),
            "--gpu-memory-utilization", "0.90", "--enforce-eager",
            "--enable-auto-tool-choice", "--tool-call-parser", "gemma4",
            "--reasoning-parser", "gemma4",
            "--limit-mm-per-prompt", '{"image":0,"audio":0,"video":0}',
            "--no-enable-log-requests",
        ], stdout=self.log, stderr=self.log)
        started = time.monotonic()
        with httpx.Client(trust_env=False, timeout=2) as client:
            while time.monotonic() - started < 24 * 60:
                if self.server.poll() is not None:
                    self.log.flush()
                    raise RuntimeError("vLLM exited:\n" + open("/tmp/vllm.log").read()[-4000:])
                try:
                    if client.get(f"http://127.0.0.1:{PORT}/health").status_code == 200:
                        hf_cache.commit()
                        return
                except httpx.HTTPError:
                    pass
                time.sleep(2)
        raise RuntimeError("vLLM startup timed out")

    @modal.method()
    async def complete(self, body: dict) -> dict:
        import httpx

        if body.get("model") != MODEL:
            return {"error": {"message": f"unexpected model {body.get('model')!r}"}}
        async with httpx.AsyncClient(trust_env=False, timeout=600) as client:
            response = await client.post(f"http://127.0.0.1:{PORT}/v1/chat/completions", json=body)
        if response.status_code != 200:
            return {"error": {"message": f"HTTP {response.status_code}: {response.text[:2000]}"}}
        return response.json()

    @modal.exit()
    def stop(self):
        if getattr(self, "server", None) and self.server.poll() is None:
            self.server.terminate()
