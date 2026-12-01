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
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = str(HERE.parents[1] / ".venv/bin/python")
RUNNER = str(HERE / "run_collaborative.py")


def plan(args) -> list[list[str]]:
    jobs = []
    for seed in args.seeds:
        for rep in range(args.reps):
            rot = (seed + rep) % 3  # counterbalance the focal agent's workspace
            common = ["--task-seed", str(seed), "--rep", str(rep), "--rotation", str(rot),
                      "--variant", args.variant, "--family", args.family, "--model", args.model,
                      "--tag", args.tag, "--rounds", str(args.rounds)]
            if args.plan in ("main", "team"):
                for comp in ("VVV", "SVV", "VVE", "SVE"):
                    jobs.append(["--mode", "team", "--composition", comp, *common])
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


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--tag", required=True)
    p.add_argument("--plan", choices=["main", "team", "isolated"], default="main")
    p.add_argument("--family", default="duplicate_cleanup")
    p.add_argument("--variant", default="hard")
    p.add_argument("--model", default="modal:gemma")
    p.add_argument("--seeds", type=int, nargs="+", required=True)
    p.add_argument("--reps", type=int, default=2)
    p.add_argument("--rounds", type=int, default=8)
    p.add_argument("--concurrency", type=int, default=12)
    args = p.parse_args()
    jobs = plan(args)
    logdir = HERE / "results" / f"{args.tag}_logs"
    logdir.mkdir(parents=True, exist_ok=True)
    print(f"{len(jobs)} sessions, concurrency {args.concurrency}", flush=True)
    done = asyncio.run(run(jobs, args.concurrency, logdir))
    print(f"finished: {done}")
    sys.exit(1 if done["fail"] else 0)


if __name__ == "__main__":
    main()
