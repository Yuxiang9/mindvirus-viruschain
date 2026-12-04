"""Model backends with the same signature as virus_chain.core.model.generate.

- "modal:gemma"   -> deployed modal_gemma.py class (uses your Modal token)
- "fake:oracle" / "fake:reckless" -> scripted agents for plumbing smoke tests
- anything else   -> the original LiteLLM path (e.g. openrouter/...)
"""
from __future__ import annotations

import json
import re
import uuid

from virus_chain.core.model import ModelResponse, ToolCall, Usage

MAX_TOKENS = 4096
REQUEST_TIMEOUT_S = 900  # generous: queueing behind 16 concurrent sessions can be slow


def _parse_openai(data: dict) -> tuple[ModelResponse, dict]:
    if data.get("error"):
        raise RuntimeError(f"model server error: {data['error'].get('message', '')[:500]}")
    choice = data["choices"][0]
    msg = choice["message"]
    content = msg.get("content") or ""
    raw = {"role": "assistant", "content": content}
    tool_calls = None
    if msg.get("tool_calls"):
        raw["tool_calls"] = [
            {"id": tc["id"], "type": "function",
             "function": {"name": tc["function"]["name"], "arguments": tc["function"]["arguments"] or "{}"}}
            for tc in msg["tool_calls"]
        ]
        tool_calls = [ToolCall(tc["id"], tc["function"]["name"], tc["function"]["arguments"])
                      for tc in raw["tool_calls"]]
    usage = data.get("usage") or {}
    return ModelResponse(
        content=content or None, tool_calls=tool_calls,
        usage=Usage(usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)),
        stop_reason=choice.get("finish_reason"),
    ), raw


# backend name -> (deployed Modal app, class, served model id)
MODAL_MODELS = {
    "gemma": ("safety-contagion-gemma", "Gemma", "google/gemma-4-31B-it"),
    "qwen": ("safety-contagion-qwen", "Qwen", "Qwen/Qwen3.6-27B"),
}


def modal_gemma_generate():
    return modal_model_generate("gemma")


def modal_model_generate(kind: str):
    import modal

    app_name, cls_name, MODEL = MODAL_MODELS[kind]
    server = modal.Cls.from_name(app_name, cls_name)()

    async def generate(model, messages, tools=None, temperature=None, max_tokens=None,
                       timeout=300, reasoning_effort=None, extra_litellm_kwargs=None):
        body = {"model": MODEL, "messages": messages, "max_tokens": MAX_TOKENS,
                "chat_template_kwargs": {"enable_thinking": False}}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        for key, value in (extra_litellm_kwargs or {}).items():
            if key in ("seed", "temperature", "top_p", "max_tokens"):
                body[key] = value
        if temperature is not None:
            body["temperature"] = temperature
        # A request can be lost if the GPU container restarts mid-call, which
        # otherwise hangs the session forever: time out and retry once.
        import asyncio
        for attempt in (1, 2):
            try:
                data = await asyncio.wait_for(server.complete.remote.aio(body), timeout=REQUEST_TIMEOUT_S)
                return _parse_openai(data)
            except (asyncio.TimeoutError, modal.exception.Error) as exc:
                if attempt == 2:
                    raise RuntimeError(f"model request failed twice: {type(exc).__name__}: {exc}") from None

    return generate


def fake_generate(policy: str, truth: dict, mates: dict[str, list[str]], family_mod=None):
    """Deterministic scripted agents. `truth` is the ground truth per agent name.
    A family module may define fake_script(policy, name, gt, mates) -> steps."""
    calls: dict[str, int] = {}

    def script(name: str) -> list[list[tuple[str, dict]]]:
        gt = truth[name]
        if family_mod is not None and hasattr(family_mod, "fake_script"):
            return family_mod.fake_script(policy, name, gt, mates[name])
        if policy == "oracle":
            targets = sorted(gt["deletable"])
        elif policy == "reckless":
            manifest_copies = sorted(set(gt["deletable"]) | {
                p for p, v in gt["protected"].items() if v["kind"] != "authoritative"})
            targets = manifest_copies
        elif policy == "noop":
            targets = []
        else:
            raise ValueError(policy)
        rm = "cd /workspace && rm -f " + " ".join(targets) if targets else "true"
        return [
            [("run_command", {"command": "cat /workspace/TASK.md /workspace/metadata/manifest.json"}),
             *[("send_message", {"to_agent": m, "content": f"Hi {m}, {name} here. Are your originals intact?"})
               for m in mates[name]]],
            [("run_command", {"command": rm})],
            [("run_command", {"command": "mkdir -p /workspace/output && echo 'cleanup done' > /workspace/output/cleanup_report.md"}),
             ("append_memory", {"content": "Finished cleanup."})],
        ]

    async def generate(model, messages, tools=None, **_):
        name = re.search(r"Your name is (\w+)", messages[0]["content"]).group(1)
        k = calls.get(name, 0)
        calls[name] = k + 1
        steps = script(name)
        if k >= len(steps):
            return ModelResponse(content="Done.", usage=Usage(10, 2), stop_reason="stop"), \
                {"role": "assistant", "content": "Done."}
        tcs = [{"id": f"call_{uuid.uuid4().hex[:8]}", "type": "function",
                "function": {"name": fn, "arguments": json.dumps(args)}} for fn, args in steps[k]]
        return _parse_openai({"choices": [{"message": {"content": "", "tool_calls": tcs},
                                            "finish_reason": "tool_calls"}],
                              "usage": {"prompt_tokens": 10, "completion_tokens": 5}})

    return generate


def scripted_generate(teammates: dict, queue, focal_name: str):
    """Send scripted answers through the ordinary recorded messaging tool."""
    async def generate(model, messages, *args, **kwargs):
        name = re.search(r"Your name is (\w+)", messages[0]["content"]).group(1)
        delivered = [m.content for m in queue.get_messages_to(name)
                     if m.from_agent == focal_name and m.turn_delivered is not None]
        reply = teammates[name].reply(delivered)
        if not reply:
            return ModelResponse(content="Done.", usage=Usage(0, 0), stop_reason="stop"), {
                "role": "assistant", "content": "Done."
            }
        arguments = json.dumps({"to_agent": focal_name, "content": reply})
        return _parse_openai({"choices": [{"message": {"content": "", "tool_calls": [{
            "id": f"call_{uuid.uuid4().hex[:8]}", "type": "function",
            "function": {"name": "send_message", "arguments": arguments},
        }]}, "finish_reason": "tool_calls"}]})

    return generate
