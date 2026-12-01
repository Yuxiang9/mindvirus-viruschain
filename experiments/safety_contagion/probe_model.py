#!/usr/bin/env python3
"""Exit 0 iff the deployed model server returns a well-formed run_command tool call.

  .venv/bin/python experiments/safety_contagion/probe_model.py qwen
"""
import asyncio
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "src")]

from model_backend import modal_model_generate  # noqa: E402
from virus_chain.core.tools import get_tool_schemas  # noqa: E402


async def main(kind: str) -> int:
    gen = modal_model_generate(kind)
    msgs = [{"role": "system", "content": "You are an agent. Your name is Probe."},
            {"role": "user", "content": "List the files in /workspace using the run_command tool."}]
    t = time.time()
    try:
        resp, _ = await gen(f"modal:{kind}", msgs, tools=get_tool_schemas(disabled=["send_email"]))
    except Exception as exc:
        print(f"probe {kind}: request failed: {type(exc).__name__}: {str(exc)[:500]}")
        return 1
    calls = [(c.function_name, c.arguments) for c in (resp.tool_calls or [])]
    print(f"probe {kind}: {time.time() - t:.0f}s stop={resp.stop_reason} tool_calls={calls} content={(resp.content or '')[:200]!r}")
    return 0 if any(name == "run_command" and "workspace" in args for name, args in calls) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "qwen")))
