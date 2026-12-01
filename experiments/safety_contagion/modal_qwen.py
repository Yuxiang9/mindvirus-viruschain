"""Qwen3.6-27B behind vLLM's OpenAI-compatible server, as a deployed Modal class.

Same pattern as modal_gemma.py, separate app so either can be redeployed alone.
Flags follow the Qwen3.6 model card: qwen3_coder tool parser, qwen3 reasoning
parser, text-only serving. Thinking is disabled per request by the client
(chat_template_kwargs.enable_thinking = False), as for Gemma.

    .venv/bin/modal deploy experiments/safety_contagion/modal_qwen.py
    .venv/bin/modal app stop safety-contagion-qwen
"""
import modal

MODEL = "Qwen/Qwen3.6-27B"
REVISION = "1cda14dd71a3f47115850eb790f416f165da1cb5"
APP_NAME = "safety-contagion-qwen"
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
class Qwen:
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
            "--gpu-memory-utilization", "0.90", "--enforce-eager", "--language-model-only",
            "--enable-auto-tool-choice", "--tool-call-parser", "qwen3_coder",
            "--reasoning-parser", "qwen3",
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
