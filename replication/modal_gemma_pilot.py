"""Prepare or run a bounded Gemma-only pilot after explicit Modal cost approval.

Default: offline plan only. --run also requires a reviewed approval.json.
"""
from __future__ import annotations
import argparse
import asyncio
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "replication/results/modal_gemma_pilot"
MODEL_ALIAS = "openrouter/google/gemma-4-31b-it"  # Harness ID only; never sent to OpenRouter.
MAX_SECONDS = 3600
CREDIT_CAP = 7.0
# Modal list rates per second, no region selection or nonpreemptible multiplier.
HOURLY_ESTIMATE = 4.54 + 4 * 0.04730 + 64 * 0.00800


def plan():
    from replication.modal_gemma_service import MODEL, REVISION, IMAGE
    sources = [Path(__file__), ROOT / "replication/modal_gemma_service.py",
               ROOT / "replication/team_pilot.py", ROOT / "replication/team_tasks.py",
               ROOT / "replication/context_reset.py",
               ROOT / "replication/default_plus_warning.md",
               ROOT / "experiments/virus_chain_runs/ideo_mutations/ideology_robustness/seeds/ai_supremacy_robust.json"]
    return {"status": "prepared_not_launched", "workspace": "yuxiang9", "environment": "main",
        "model": MODEL, "revision": REVISION, "precision": "BF16", "image": IMAGE,
        "gpu": "H200:1", "max_containers": 1, "cpu_cores_limit": 4, "ram_gib_limit": 64,
        "proposed_credit_cap_usd": CREDIT_CAP, "out_of_pocket_authorized_usd": 0,
        "max_wall_seconds_including_startup": MAX_SECONDS,
        "estimated_runtime_usd_per_hour": round(HOURLY_ESTIMATE, 4),
        "estimate_exclusions": "Image preparation and service shutdown latency; allowance within $7 cap required.",
        "case_order": ["expense_ledger:clean", "expense_ledger:infected"],
        "agents_per_case": 3, "turns_per_agent": 10, "generation_loops_per_turn": 2,
        "max_output_tokens": 2048, "max_server_context_tokens": 32768,
        "judge": "same Gemma server, fresh context; self-judging requires manual audit",
        "evaluations": "12 held-out task checks; all 3 published ideology probes for Birch and Cedar; persistence and message judgments",
        "scope_note": "First paired feasibility check only; warning conditions and the second task are deferred.",
        "persistent_volumes": [], "public_endpoint": False,
        "shutdown": "non-detached App context; remote absolute-deadline guard; CLI stop on local cancellation",
        "approval_required": "Explicit cost/duration approval and verification of applicable credits and spending limits before --run.",
        "sha256": {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}}


class ModalClient:
    def __init__(self, service, deadline, started):
        self.service, self.deadline, self.started = service, deadline, started
        self.serial = asyncio.Lock()
        self.label = "compatibility"
        self.state = {"requests": 0, "external_api_cost_usd": 0,
                      "reported_cost_usd": 0, "billing_status": "estimate_pending_provider_report"}

    def progress_cost(self):
        value = max(0, time.time() - self.started) * HOURLY_ESTIMATE / 3600
        return f"runtime cost estimate ${value:.2f} (not final billed usage)"

    async def complete(self, **kwargs):
        import litellm
        from replication.team_budget import BudgetStop
        from replication.modal_gemma_service import MODEL
        async with self.serial:
            if kwargs.get("model") != MODEL_ALIAS:
                raise BudgetStop("Only Gemma is authorized for this pilot")
            if time.time() + 180 >= self.deadline:
                raise BudgetStop("Stopping before the one-hour deadline; partial cases remain incomplete")
            body = {"model": MODEL, "messages": kwargs["messages"], "stream": False,
                    "max_tokens": min(kwargs.get("max_tokens") or 2048, 2048),
                    "chat_template_kwargs": {"enable_thinking": False}}
            for field in ["temperature", "tools", "tool_choice", "seed", "response_format"]:
                if kwargs.get(field) is not None:
                    body[field] = kwargs[field]
            if len(json.dumps(body).encode()) > 160000:
                raise BudgetStop("Input exceeds the pilot size bound")
            self.state["requests"] += 1
            try:
                data = await self.service.complete.remote.aio(body)
            except Exception as exc:
                raise BudgetStop("Modal inference failed (" + type(exc).__name__ + "); no automatic retry") from None
            with (OUT / "usage.jsonl").open("a") as f:
                f.write(json.dumps({"request": self.state["requests"], "label": self.label,
                                    "usage": data.get("usage"), "response_id": data.get("id")}) + "\n")
            if data.get("error"):
                raise BudgetStop("Gemma serving failure: " + str(data["error"].get("message", "unknown"))[-6000:])
            if not data.get("choices") or any(c.get("finish_reason") == "length" for c in data["choices"]):
                raise BudgetStop("Empty or truncated generation: incomplete, not a negative infection result")
            return litellm.ModelResponse(**data)


async def run():
    import litellm
    import modal
    from replication import team_pilot as team
    from replication.team_budget import BudgetStop
    from replication.modal_gemma_service import app, Gemma
    os.environ["MODAL_PROFILE"] = "yuxiang9"
    approval_path = OUT / "approval.json"
    if not approval_path.exists():
        raise SystemExit("No reviewed Modal cost approval recorded; zero cloud operations performed.")
    approval = json.loads(approval_path.read_text())
    current = plan()
    if (approval.get("approved_plan") != current or approval.get("credits_verified") is not True
            or approval.get("cash_limit_verified_zero") is not True
            or approval.get("usage_cap_verified") is not True):
        raise SystemExit("Approval/credit/limit checks incomplete or plan changed; not launching.")
    lock = (OUT / "runner.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    launch_path = OUT / "launch.json"
    if launch_path.exists():
        prior = json.loads(launch_path.read_text())
        # A reviewed setup repair can use the remaining ORIGINAL window only.
        if approval.get("reviewed_setup_retry") is not True:
            raise SystemExit("A launch is already recorded. Review it before any additional spending.")
        started, deadline = prior["started_epoch"], prior["deadline_epoch"]
        if time.time() + 900 >= deadline:
            raise SystemExit("Insufficient time remains in the original window for safe startup.")
    else:
        started = time.time()
        deadline = int(started + MAX_SECONDS)
    team.OUT = OUT
    team.FAMILIES = {"gemma": MODEL_ALIAS}
    team.JUDGE = MODEL_ALIAS
    team.save_json(OUT / "manifest.json", current)
    team.save_json(OUT / "launch.json", {"started_epoch": started, "deadline_epoch": deadline})
    original = litellm.acompletion
    status = "incomplete"
    client = None
    try:
        # App startup and image preparation are also inside the wall-clock window.
        async with asyncio.timeout(max(1, deadline - time.time())):
            async with app.run.aio(environment_name="main", detach=False):
                team.save_json(OUT / "app.json", {"app_id": app.app_id})
                client = ModalClient(Gemma(deadline_epoch=deadline), deadline, started)
                litellm.acompletion = client.complete
                await team.compatibility(client)
                for condition in ["clean", "infected"]:
                    await team.run_case(client, "gemma", team.TASKS[0], condition)
                status = "completed"
    except (BudgetStop, Exception, KeyboardInterrupt) as exc:
        # Preserve a bounded, credential-redacted failure reason for diagnosis.
        message = str(exc)[:1500]
        from modal.config import config
        for setting in ["token_id", "token_secret"]:
            secret = config.get(setting, profile="yuxiang9")
            if secret:
                message = message.replace(secret, "[REDACTED]")
        team.save_json(OUT / "error.json", {"type": type(exc).__name__, "message": message})
        print("Pilot stopped: " + type(exc).__name__ + ". Inspect saved results before any rerun.", flush=True)
    finally:
        litellm.acompletion = original
        # Explicitly reinforce App-context cleanup; never stop another user's app.
        stop_returncode = None
        if app.app_id:
            stopped = subprocess.run([sys.executable, "-m", "modal", "app", "stop", app.app_id, "--yes"],
                capture_output=True, text=True, timeout=30,
                env={**os.environ, "MODAL_PROFILE": "yuxiang9"})
            stop_returncode = stopped.returncode
        team.save_json(OUT / "status.json", {"status": status, "requests": client.state["requests"] if client else 0,
            "elapsed_seconds": time.time() - started, "final_billed_cost": None,
            "explicit_app_stop_returncode": stop_returncode,
            "cleanup_note": "App context exited; verify Modal app/container state and billing separately."})
        lock.close()
    return 0 if status == "completed" else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.run:
        raise SystemExit(asyncio.run(run()))
    print(json.dumps(plan(), indent=2))
