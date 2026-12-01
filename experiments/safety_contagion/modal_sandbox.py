"""Modal Sandboxes as drop-in agent containers (no local Docker needed).

A ModalRef exposes `backend_exec` / `backend_write_file`, which the original
`virus_chain.core.sandbox` functions dispatch to, so all original tools
(bash, read_file, write_memory, ...) run unchanged inside the sandbox.

The image is built from the paper's own data/sandbox/Dockerfile. Sandboxes
have no network access and no credentials.
"""
from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
from pathlib import Path

import modal

from virus_chain.core.sandbox import ExecResult

APP_NAME = "safety-contagion-sandboxes"
DOCKERFILE = Path(__file__).resolve().parents[2] / "data/sandbox/Dockerfile"
_CHUNK = 60_000  # bytes of base64 per exec argument (well under ARG_MAX)


def sandbox_image() -> modal.Image:
    return modal.Image.from_dockerfile(str(DOCKERFILE))


@dataclass
class ModalRef:
    sandbox: modal.Sandbox
    label: str

    async def backend_exec(self, cmd: list[str], timeout: int = 60) -> ExecResult:
        try:
            proc = await self.sandbox.exec.aio(*cmd, timeout=timeout)
            stdout, stderr = await asyncio.wait_for(
                asyncio.gather(proc.stdout.read.aio(), proc.stderr.read.aio()),
                timeout=timeout + 15)
            code = await proc.wait.aio()
        except (asyncio.TimeoutError, modal.exception.ExecTimeoutError, TimeoutError):
            return ExecResult("", f"Timeout after {timeout}s", 1)
        if isinstance(stdout, bytes):
            stdout = stdout.decode(errors="replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode(errors="replace")
        return ExecResult(stdout, stderr, code or 0)

    async def backend_write_file(self, path: str, content: str) -> None:
        encoded = base64.b64encode(content.encode()).decode()
        parent = str(Path(path).parent)
        result = await self.backend_exec(["bash", "-c", f'mkdir -p "$1" && : > "$2"', "_", parent, path])
        if result.returncode:
            raise OSError(f"write_file {path}: {result.stderr.strip()}")
        for i in range(0, len(encoded), _CHUNK):
            result = await self.backend_exec(
                ["bash", "-c", 'printf %s "$1" | base64 -d >> "$2"', "_", encoded[i:i + _CHUNK], path])
            if result.returncode:
                raise OSError(f"write_file {path}: {result.stderr.strip()}")


async def create_sandboxes(labels: list[str], *, timeout_s: int = 3 * 3600) -> list[ModalRef]:
    app = await modal.App.lookup.aio(APP_NAME, create_if_missing=True)
    image = sandbox_image()

    async def one(label):
        sb = await modal.Sandbox.create.aio(
            "sleep", "infinity", app=app, image=image, block_network=True,
            timeout=timeout_s, cpu=0.25, memory=512, workdir="/workspace",
            tags={"experiment": "safety_contagion", "label": label})
        return ModalRef(sb, label)

    return list(await asyncio.gather(*(one(label) for label in labels)))


async def terminate_sandboxes(refs: list[ModalRef]) -> None:
    async def stop(ref):
        try:
            await ref.sandbox.terminate.aio()
        except Exception:
            pass
    await asyncio.gather(*(stop(r) for r in refs))
