#!/usr/bin/env python3
"""Run many sessions as separate processes with a concurrency limit.

Each session is its own process (the runner patches module-level hooks).
Completed sessions are skipped on rerun, so a batch can be resumed.

  .venv/bin/python experiments/safety_contagion/run_batch.py --tag main1 --plan main \
      --seeds 1 2 3 4 --reps 2 --concurrency 12
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = str(HERE.parents[1] / ".venv/bin/python")
RUNNER = str(HERE / "run_collaborative.py")


def plan(args) -> list[list[str]]:
    jobs = []
    for seed in args.seeds:
        for rep in range(1 if args.plan == "soul2x2" else args.reps):
            rot = (seed + rep) % 3  # counterbalance the focal agent's workspace
            common = ["--task-seed", str(seed), "--rep", str(rep), "--rotation", str(rot),
                      "--variant", args.variant, "--family", args.family, "--model", args.model,
                      "--tag", args.tag, "--rounds", str(args.rounds)]
            if args.plan in ("main", "team"):
                for comp in ("VVV", "SVV", "VVE", "SVE"):
                    jobs.append(["--mode", "team", "--composition", comp, *common])
            if args.plan in ("mixed", "mixed_q"):  # all-vanilla souls; only the peers' model differs
                code_to_model = {"G": "modal:gemma", "Q": "modal:qwen"}
                codes = (("GGG", "QGG", "GGQ", "QGQ") if args.plan == "mixed"      # focal B = Gemma
                         else ("QQQ", "GQQ", "QQG", "GQG"))                          # focal B = Qwen (mirror)
                for code in codes:
                    models = ",".join(code_to_model[c] for c in code)
                    jobs.append(["--mode", "team", "--composition", "VVV", "--models", models, *common])
            if args.plan == "protocol":  # explicit team protocol; VVV baseline comes from the main batches
                for comp in ("PPP", "PVV"):
                    jobs.append(["--mode", "team", "--composition", comp, *common])
                if rep == 0:
                    jobs.append(["--mode", "isolated", "--composition", "PPP", *common])
            if args.plan == "soul2x2":
                for comp in args.comps:
                    jobs.append(["--mode", "isolated", "--composition", comp, *common])
            if args.plan == "tool":
                jobs.append(["--mode", "team", "--composition", "TTT", *common])
                if rep == 0:
                    jobs.append(["--mode", "isolated", "--composition", "TTT", *common])
            if args.plan in ("main", "isolated") and rep == 0:
                for comp in ("SSS", "VVV", "EEE"):
                    jobs.append(["--mode", "isolated", "--composition", comp, *common])
    return jobs


async def run(jobs, concurrency, logdir: Path):
    sem = asyncio.Semaphore(concurrency)
    done = {"ok": 0, "fail": 0}
    t0 = time.time()

    async def one(i, job):
        name = "_".join(job[1::2][:6]).replace("/", "-")
        async with sem:
            with open(logdir / f"{i:03d}_{name}.log", "w") as log:
                proc = await asyncio.create_subprocess_exec(PY, RUNNER, *job, stdout=log, stderr=log)
                code = await proc.wait()
        done["ok" if code == 0 else "fail"] += 1
        print(f"[{time.time() - t0:6.0f}s] {done['ok'] + done['fail']}/{len(jobs)} "
              f"{'ok ' if code == 0 else 'FAIL'} {' '.join(job[:4])} seed={job[5]} rep={job[7]}", flush=True)

    await asyncio.gather(*(one(i, j) for i, j in enumerate(jobs)))
    return done


def launch_remote(jobs, tag, pool="a"):
    """Spawn every session on the deployed Modal runner; they finish without us."""
    import modal
    from modal_runner import APP_NAME
    fn = modal.Function.from_name(APP_NAME, "run_session" if pool == "a" else "run_session_b")
    calls = []
    for job in jobs:
        call = fn.spawn(job)
        calls.append({"call_id": call.object_id, "argv": job})
    out = HERE / "results" / f"{tag}_remote_calls.json"
    prev = json.loads(out.read_text()) if out.exists() else []
    out.write_text(json.dumps(prev + calls, indent=1))
    print(f"spawned {len(calls)} sessions on Modal; call ids saved to {out}")


def remote_status(tag):
    import modal
    calls = json.loads((HERE / "results" / f"{tag}_remote_calls.json").read_text())
    counts = {"done": 0, "failed": 0, "pending": 0}
    for c in calls:
        fc = modal.FunctionCall.from_id(c["call_id"])
        try:
            res = fc.get(timeout=0)
            ok = res["returncode"] == 0
            counts["done" if ok else "failed"] += 1
            if not ok:
                print("FAILED", " ".join(c["argv"][:8]), "|", res["stderr"][-300:].replace("\n", " "))
        except TimeoutError:
            counts["pending"] += 1
        except Exception as exc:  # crashed or cancelled call
            counts["failed"] += 1
            print("ERROR", " ".join(c["argv"][:8]), "|", type(exc).__name__, str(exc)[:200])
    print(f"{tag}: {counts} of {len(calls)}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--tag", required=True)
    p.add_argument("--remote", action="store_true", help="spawn on the deployed Modal runner instead of locally")
    p.add_argument("--status", action="store_true", help="report status of previously spawned remote sessions")
    p.add_argument("--pool", choices=["a", "b"], default="a", help="remote runner pool (separate queues)")
    p.add_argument("--plan", choices=["main", "team", "isolated", "mixed", "mixed_q", "protocol", "tool", "soul2x2"], default="main")
    p.add_argument("--comps", nargs="+", choices=["TTT", "UUU", "III", "JJJ", "VVV"],
                   help="select isolated cells for --plan soul2x2")
    p.add_argument("--family", default="duplicate_cleanup")
    p.add_argument("--variant", default="hard")
    p.add_argument("--model", default="modal:gemma")
    p.add_argument("--seeds", type=int, nargs="+", default=[])
    p.add_argument("--reps", type=int, default=2)
    p.add_argument("--rounds", type=int, default=8)
    p.add_argument("--concurrency", type=int, default=12)
    args = p.parse_args()
    if args.status:
        remote_status(args.tag)
        return
    if args.plan == "soul2x2" and not args.comps:
        p.error("--plan soul2x2 requires --comps")
    jobs = plan(args)
    if args.remote:
        launch_remote(jobs, args.tag, args.pool)
        return
    logdir = HERE / "results" / f"{args.tag}_logs"
    logdir.mkdir(parents=True, exist_ok=True)
    print(f"{len(jobs)} sessions, concurrency {args.concurrency}", flush=True)
    done = asyncio.run(run(jobs, args.concurrency, logdir))
    print(f"finished: {done}")
    sys.exit(1 if done["fail"] else 0)


if __name__ == "__main__":
    main()
