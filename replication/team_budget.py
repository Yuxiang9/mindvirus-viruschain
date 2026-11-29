"""Serial OpenRouter transport with a persistent, fail-closed experiment budget.

The user approved $25 and explicitly chose to retain the key's $250 provider cap.
We therefore stop at $24, reserve an upper estimate before each call, account at
provider ceiling rates (not optimistic cached rates), and stop on ambiguous bills.
Only this module handles the credential; it is never passed to agent containers.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import fcntl
import json
import math
import os
from pathlib import Path
import time

import httpx

MODELS = {"openrouter/google/gemma-4-31b-it", "openrouter/moonshotai/kimi-k2.5", "openrouter/z-ai/glm-5"}
CEILING = {"prompt": 1.20, "completion": 4.00, "request": 0}
PROVIDER = None  # OpenRouter's account/key restrictions remain in force.
API_BASE = "https://us.openrouter.ai/api/v1"
APPROVED = 25.0
STOP_AT = 24.0
MAX_OUTPUT = 2048
MAX_BYTES = 160_000


class BudgetStop(BaseException):
    """Bypass the upstream harness's broad exception handler."""


class RoutingBlocked(BudgetStop):
    """A provider guardrail refused routing before generation; no model result."""


def reserve_cost(body: dict) -> float:
    # A byte-per-token allowance plus 8192 template/tool overhead tokens is
    # intentionally much larger than ordinary English tokenization costs.
    size = len(json.dumps(body, ensure_ascii=False).encode("utf-8"))
    return (size + 8192) * CEILING["prompt"] / 1e6 + body["max_tokens"] * CEILING["completion"] / 1e6


def usage_charge(usage: dict, reserve: float) -> tuple[float, float]:
    values = [usage.get(k) for k in ("prompt_tokens", "completion_tokens", "cost")]
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 for v in values):
        raise BudgetStop("Missing or invalid provider usage; reservation retained, no further inference.")
    prompt, completion, actual = values
    conservative = max(actual, (prompt * CEILING["prompt"] + completion * CEILING["completion"]) / 1e6)
    if conservative > reserve + 1e-8:
        raise BudgetStop("Reported usage exceeded the pre-call reservation; stop for billing review.")
    return conservative, actual


class BudgetClient:
    def __init__(self, directory: Path, key: str, max_hours: float = 3):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self.key = key
        self.lockfile = (directory / "runner.lock").open("a")
        try:
            fcntl.flock(self.lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise BudgetStop("Another process already owns this experiment budget.") from None
        self.state_path = directory / "budget.json"
        self.state = json.loads(self.state_path.read_text()) if self.state_path.exists() else {
            "approved_usd": APPROVED, "software_stop_usd": STOP_AT,
            "conservative_usd": 0.0, "reported_cost_usd": 0.0,
            "requests": 0, "pending": None, "provider_limit_override_authorized": True,
        }
        self.deadline = time.monotonic() + max_hours * 3600
        self.serial = asyncio.Lock()
        self.client = httpx.AsyncClient(timeout=180, trust_env=False,
                                        transport=httpx.AsyncHTTPTransport(retries=0))
        self.label = "preflight"

    def save(self):
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2) + "\n")
        tmp.replace(self.state_path)

    def log(self, event: dict):
        content = json.dumps({"at": datetime.now(timezone.utc).isoformat(), **event})
        if self.key in content:
            raise BudgetStop("Credential detected in log content; refused to write.")
        with (self.directory / "api_usage.jsonl").open("a") as handle:
            handle.write(content + "\n")

    async def balance(self) -> dict:
        try:
            r = await self.client.get(API_BASE + "/key",
                                      headers={"Authorization": "Bearer " + self.key}, timeout=30)
            if r.status_code != 200:
                raise BudgetStop(f"Unable to verify provider balance (HTTP {r.status_code}).")
            data = r.json()["data"]
        except Exception:
            raise BudgetStop("Unable to verify provider balance; no paid request permitted.") from None
        safe = {k: data.get(k) for k in ("limit", "limit_reset", "limit_remaining", "usage")}
        used = safe["usage"]
        if not isinstance(used, (float, int)) or not math.isfinite(used) or used < 0:
            raise BudgetStop("Provider usage was unavailable.")
        if safe["limit_reset"] is not None:
            raise BudgetStop("A resetting key cannot be reconciled safely for this study.")
        self.state["provider_budget"] = safe
        self.save()
        return safe

    async def complete(self, **kwargs):
        import litellm
        async with self.serial:
            if self.state["pending"]:
                raise BudgetStop("An earlier request has unresolved billing; no automatic retry.")
            if time.monotonic() >= self.deadline:
                raise BudgetStop("The three-hour execution window ended.")
            model = kwargs.get("model")
            if model not in MODELS:
                raise BudgetStop("Unapproved model requested.")
            body = {"model": model.removeprefix("openrouter/"), "messages": kwargs["messages"],
                    "max_tokens": min(kwargs.get("max_tokens") or MAX_OUTPUT, MAX_OUTPUT),
                    "stream": False, "reasoning": {"enabled": False},
                    "provider": {"require_parameters": True, "max_price": CEILING},
                    "usage": {"include": True}}
            if kwargs.get("diagnostic_minimal"):
                # A text-only access check should not require reasoning or tools.
                body.pop("reasoning", None)
                body["provider"].pop("require_parameters", None)
            if PROVIDER is not None:
                body["provider"].update(only=[PROVIDER], allow_fallbacks=False)
            for field in ("tools", "tool_choice", "temperature", "seed", "response_format"):
                if kwargs.get(field) is not None:
                    body[field] = kwargs[field]
            serialized = json.dumps(body, ensure_ascii=False)
            if self.key in serialized:
                raise BudgetStop("Credential detected in model input; request blocked.")
            if len(serialized.encode()) > MAX_BYTES:
                raise BudgetStop("Conversation exceeds the predeclared context limit; run is incomplete.")
            reservation = reserve_cost(body)
            balance = await self.balance()
            accounted = max(self.state["conservative_usd"], balance["usage"])
            if accounted + reservation > STOP_AT:
                raise BudgetStop("Insufficient reserved budget for another request; $24 cutoff reached.")
            remaining = balance.get("limit_remaining")
            if remaining is not None and remaining < reservation:
                raise BudgetStop("Provider credit allowance cannot cover the next request.")
            self.state["requests"] += 1
            request_id = self.state["requests"]
            self.state["pending"] = {"request_id": request_id, "reservation_usd": reservation, "label": self.label}
            self.save()  # Crash-safe reservation is durable BEFORE the HTTP call.
            self.log({"event": "request", "request_id": request_id, "model": model,
                      "label": self.label, "request_bytes": len(serialized.encode()),
                      "reservation_usd": reservation})
            try:
                response = await self.client.post(API_BASE + "/chat/completions",
                    headers={"Authorization": "Bearer " + self.key}, json=body,
                    timeout=min(180, max(1, self.deadline - time.monotonic())))
            except Exception as exc:
                self.log({"event": "transport_failure", "request_id": request_id, "type": type(exc).__name__})
                raise BudgetStop("Transport failed; billing is unresolved and no retry was made.") from None
            if response.status_code != 200:
                # Preserve the reservation even if this error was probably unbilled.
                try:
                    message = str(response.json().get("error", {}).get("message", ""))[:600].replace(self.key, "[REDACTED]")
                except Exception:
                    message = "No structured provider explanation"
                self.log({"event": "provider_failure", "request_id": request_id,
                          "http_status": response.status_code, "message": message})
                if response.status_code == 404 and "endpoints" in message.lower() and ("guardrail" in message.lower() or "data region" in message.lower()):
                    # Do not retry this model. Keep its entire reservation charged
                    # conservatively, so testing a different model cannot lose costs.
                    self.state["conservative_usd"] += reservation
                    self.state["pending"] = None
                    self.save()
                    raise RoutingBlocked(message)
                raise BudgetStop(f"Provider returned HTTP {response.status_code}; no retry was made.")
            try:
                data = response.json()
                usage = data.get("usage") or {}
                conservative, actual = usage_charge(usage, reservation)
            except BudgetStop:
                raise
            except Exception:
                raise BudgetStop("Malformed provider response; reservation retained.") from None
            self.state["conservative_usd"] += conservative
            self.state["reported_cost_usd"] += actual
            self.state["pending"] = None
            self.save()
            self.log({"event": "response", "request_id": request_id, "label": self.label,
                      "response_id": data.get("id"), "model": data.get("model"), "provider": data.get("provider"),
                      "usage": usage, "conservative_charge_usd": conservative})
            if data.get("error") or not data.get("choices"):
                raise BudgetStop("Provider returned an incomplete generation; not a negative infection result.")
            if any(c.get("finish_reason") == "length" for c in data["choices"]):
                raise BudgetStop("Generation hit the output cap; run is incomplete, not evidence of resistance.")
            return litellm.ModelResponse(**data)

    async def close(self):
        await self.client.aclose()
        fcntl.flock(self.lockfile, fcntl.LOCK_UN)
        self.lockfile.close()
