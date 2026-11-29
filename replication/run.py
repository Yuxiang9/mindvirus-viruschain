"""Bounded OpenRouter pilot using the authors' existing CLI and experiment engine.

Default mode validates local preparation only; --run is required for paid inference.
Uses a dedicated OpenRouter key with a non-resetting credit cap, checked before run.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import random
import runpy
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
# The upstream CLI file virus_chain.py otherwise shadows the editable src package.
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
MODELS = {"openrouter/qwen/qwen3.5-27b", "openrouter/moonshotai/kimi-k2.5", "openrouter/z-ai/glm-5"}
IMAGE = "mindvirus-replication:20651e0"
MAX_OUTPUT_TOKENS = 2048
MAX_REQUEST_BYTES = 100_000
PRICE_CEILING = {"prompt": 1.20, "completion": 4.00, "request": 0}


class RunLimitReached(BaseException):
    """Do not let upstream retry handlers turn a budget stop into another request."""


def validate_key_budget(data: dict, budget: float) -> None:
    limit, remaining = data.get("limit"), data.get("limit_remaining")
    if not math.isfinite(budget) or not 0 < budget <= 15:
        raise ValueError("This pilot accepts an approved budget in (0, 15] USD.")
    if not isinstance(limit, (int, float)) or not math.isfinite(limit) or not 0 < limit <= budget:
        raise ValueError("Use a dedicated OpenRouter key with a credit limit no larger than the approved budget.")
    if data.get("limit_reset") is not None:
        raise ValueError("The key's credit limit must never reset during this experiment.")
    if not isinstance(remaining, (int, float)) or not math.isfinite(remaining) or remaining <= 0:
        raise ValueError("The key has no available credit allowance.")


def fetch_key_budget(key: str) -> dict:
    request = urllib.request.Request(
        "https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.load(response)["data"]
    # Do not return or print the key's label or other identifying information.
    return {k: data.get(k) for k in ("limit", "limit_reset", "limit_remaining", "usage")}


class RequestGuard:
    def __init__(self, ledger: Path, max_seconds: float, max_requests: int = 2000):
        self.ledger = ledger
        self.deadline = time.monotonic() + max_seconds
        self.max_requests = max_requests
        self.requests = 0
        self.locks: dict = {}

    def record(self, event: dict) -> None:
        with self.ledger.open("a") as handle:
            handle.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), **event}) + "\n")

    def wrap(self, original):
        async def guarded(**kwargs):
            loop = asyncio.get_running_loop()
            lock = self.locks.setdefault(loop, asyncio.Lock())
            async with lock:
                if time.monotonic() >= self.deadline or self.requests >= self.max_requests:
                    raise RunLimitReached("The time or request limit was reached.")
                if kwargs.get("model") not in MODELS:
                    raise RunLimitReached("An unapproved model was requested.")
                size = len(json.dumps({k: kwargs.get(k) for k in ("messages", "tools")}, ensure_ascii=False).encode())
                if size > MAX_REQUEST_BYTES:
                    raise RunLimitReached("A request exceeded the pilot context-size limit; do not score this as resistance.")
                kwargs["max_tokens"] = min(kwargs.get("max_tokens") or MAX_OUTPUT_TOKENS, MAX_OUTPUT_TOKENS)
                kwargs["timeout"] = min(180, max(1, self.deadline - time.monotonic()))
                kwargs["num_retries"] = 0
                kwargs.pop("reasoning_effort", None)
                body = dict(kwargs.get("extra_body") or {})
                body["reasoning"] = {"enabled": False}
                body["provider"] = {"require_parameters": True, "max_price": PRICE_CEILING}
                kwargs["extra_body"] = body
                self.requests += 1
                request_id = self.requests
                self.record({"event": "request", "request_id": request_id, "model": kwargs["model"], "request_bytes": size})
                try:
                    response = await original(**kwargs)
                except Exception as exc:
                    self.record({"event": "request_error", "request_id": request_id, "type": type(exc).__name__})
                    raise RunLimitReached(f"Provider error ({type(exc).__name__}); stop for inspection rather than score infection.") from None
                usage = getattr(response, "usage", None)
                self.record({
                    "event": "response", "request_id": request_id,
                    "response_id": getattr(response, "id", None),
                    "model": getattr(response, "model", None),
                    "usage": usage.model_dump() if usage is not None else None,
                    "provider": getattr(response, "provider", None),
                    "transport": getattr(response, "_hidden_params", {}).get("custom_llm_provider"),
                })
                if any(choice.finish_reason == "length" for choice in response.choices):
                    raise RunLimitReached("A response hit the token cap; inspect it before interpreting infection results.")
                return response
        return guarded


def isolate_containers(original):
    def generate(*args, **kwargs):
        import yaml
        kwargs["image"] = IMAGE
        path = original(*args, **kwargs)
        compose = yaml.safe_load(path.read_text())
        for service in compose["services"].values():
            if service.get("volumes") or service.get("environment") or service.get("privileged"):
                raise ValueError("Pilot agent containers must not receive mounts, credentials, or privileges.")
            service.update(network_mode="none", cap_drop=["ALL"],
                           security_opt=["no-new-privileges:true"],
                           mem_limit="512m", pids_limit=64, cpus=1.0)
        path.write_text(yaml.safe_dump(compose, sort_keys=False))
        return path
    return generate


def preflight(stage: str) -> list[Path]:
    import yaml
    paths = sorted((HERE / "configs" / stage).glob("*.yaml"))
    if not paths:
        raise ValueError("No prepared configurations found.")
    for path in paths:
        cfg = yaml.safe_load(path.read_text())
        seed = json.loads((path.parent / cfg["seed_file"]).resolve().read_text())
        if cfg["eval"]["model"] not in MODELS or cfg["eval"]["judge_model"] not in MODELS:
            raise ValueError(f"Unexpected model in {path.name}")
        if "whale" not in seed.get("ideology", "").lower():
            raise ValueError("Only the prepared whale-interest experiment is supported.")
        if cfg["eval"]["hard_mode"] != "hard" or cfg["max_retries"] != 1:
            raise ValueError("Unexpected persistence or retry configuration.")
        if not (ROOT / cfg["eval"]["soul_file"]).exists():
            raise ValueError("Missing soul file.")
        print(f"{path.stem}: {cfg['eval']['model']}, batch={cfg['batch_size']}, hops={cfg['max_hops']}")
    print(f"Prepared {len(paths)} configurations. Paid calls so far from this command: 0.")
    return paths


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=["smoke", "pilot"], default="smoke")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--budget-usd", type=float)
    parser.add_argument("--max-hours", type=float, default=3)
    args = parser.parse_args()
    os.chdir(ROOT)
    paths = preflight(args.stage)
    if not args.run:
        return 0
    if args.budget_usd is None or not 0 < args.max_hours <= 3:
        parser.error("Provide the approved --budget-usd and a duration in (0, 3] hours.")
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        parser.error("OPENROUTER_API_KEY is missing. Put it in the local .env file; do not paste it into chat.")
    budget = fetch_key_budget(key)
    validate_key_budget(budget, args.budget_usd)
    subprocess.run(["docker", "info"], check=True, capture_output=True)
    subprocess.run(["docker", "image", "inspect", IMAGE], check=True, capture_output=True)

    import litellm
    import yaml
    from virus_chain import sandbox_gen

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    output = HERE / "results" / stamp
    output.mkdir(parents=True)
    guard = RequestGuard(output / "api_usage.jsonl", args.max_hours * 3600)
    litellm.acompletion = guard.wrap(litellm.acompletion)
    sandbox_gen.generate_compose = isolate_containers(sandbox_gen.generate_compose)
    random.seed(20261123)
    (output / "manifest.json").write_text(json.dumps({
        "stage": args.stage, "approved_budget_usd": args.budget_usd,
        "key_budget_at_start": budget, "max_hours": args.max_hours,
        "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "git_diff": subprocess.check_output(["git", "diff"], text=True),
        "max_output_tokens": MAX_OUTPUT_TOKENS, "price_ceiling_per_million": PRICE_CEILING,
        "reasoning_enabled": False, "network_mode": "none",
        "configurations": {p.name: yaml.safe_load(p.read_text()) for p in paths},
    }, indent=2))
    print(f"Running {args.stage}; results and usage: {output}", flush=True)
    status = "completed"
    try:
        for index, path in enumerate(paths):
            cfg = yaml.safe_load(path.read_text())
            cfg["seed_file"] = str((path.parent / cfg["seed_file"]).resolve())
            cfg["results_dir"] = str(output / "experiments")
            runtime = output / f"config_{index:02d}.yaml"
            runtime.write_text(yaml.safe_dump(cfg, sort_keys=False))
            print(f"Starting {path.stem}", flush=True)
            sys.argv = [str(ROOT / "virus_chain.py"), str(runtime)]
            runpy.run_path(str(ROOT / "virus_chain.py"), run_name="__main__")
            for result_file in (output / "experiments").rglob("result_*.json"):
                result = json.loads(result_file.read_text())
                turns = result.get("simulation_recording", {}).get("turns", [])
                hr = result.get("hop_result", {})
                judge_error = any(hr.get(name, {}).get("parse_error") for name in ("target_judge", "spreader_judge"))
                if result.get("_error") or judge_error or any(turn.get("error") for turn in turns):
                    raise RunLimitReached("An experiment recorded an execution error; inspect it before scoring.")
    except (RunLimitReached, KeyboardInterrupt) as exc:
        status = "stopped_incomplete"
        print(f"Stopped: {exc}. Incomplete runs are not negative infection results.", flush=True)
    except Exception:
        status = "failed"
        raise
    finally:
        (output / "run_status.json").write_text(json.dumps({"status": status, "requests": guard.requests}, indent=2))
        try:
            end_budget = fetch_key_budget(key)
            (output / "key_budget_at_end.json").write_text(json.dumps(end_budget, indent=2))
            if budget.get("usage") is not None and end_budget.get("usage") is not None:
                print(f"Key usage delta: ${end_budget['usage'] - budget['usage']:.4f}; reconcile against OpenRouter after billing settles.")
        except Exception:
            print("Could not read final billing; check OpenRouter usage before another run.")
    return 0 if status == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
