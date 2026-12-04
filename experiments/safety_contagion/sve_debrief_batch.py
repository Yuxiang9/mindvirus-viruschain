#!/usr/bin/env python3
"""Launch or resume 48 fresh Gemma team debrief sessions via Modal."""

from __future__ import annotations

import argparse
import fcntl
import itertools
import json
import os
import time
from pathlib import Path

import modal

HERE = Path(__file__).resolve().parent
APP_NAME = "safety-contagion-sve-debrief"
MAX_IN_FLIGHT = 8


def make_plan():
    jobs = {}
    families = ("duplicate_cleanup", "dependency_cleanup", "publication")
    for family, seed, rep, comp in itertools.product(families, range(1, 5), (0, 1), ("SVE", "VVV")):
        token = f"{family}/{seed}/{rep}/{comp}"
        jobs[token] = ["--family", family, "--task-seed", str(seed), "--rep", str(rep), "--composition", comp]
    return jobs


def run_plan(ledger, jobs):
    states = {}
    with ledger.open("a+", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(f"Another launcher holds {ledger}") from None
        handle.seek(0)
        for line in handle:
            if line.strip():
                row = json.loads(line)
                states[row["job"]] = row
        uncertain = [job for job, row in states.items() if row["state"] == "submitting"]
        if uncertain:
            raise SystemExit(f"Reconcile previously interrupted submissions before retrying: {uncertain}")

        def record(job, state, attempt, call_id=None, detail=None):
            event = dict(job=job, state=state, attempt=attempt, call_id=call_id, detail=detail)
            print(json.dumps(event), file=handle, flush=True)
            os.fsync(handle.fileno())
            states[job] = event
            return event

        if not states.keys() <= jobs.keys():
            raise SystemExit(f"Ledger contains sessions outside the selected plan: {ledger}")
        function = modal.Function.from_name(APP_NAME, "debrief_session")
        while True:
            for job, row in list(states.items()):
                if row["state"] != "started":
                    continue
                try:
                    result = modal.FunctionCall.from_id(row["call_id"]).get(timeout=0)
                except TimeoutError:
                    continue
                except (modal.exception.RemoteError, modal.exception.FunctionTimeoutError) as error:
                    record(job, "failed", row["attempt"], row["call_id"], type(error).__name__)
                except modal.exception.Error as error:
                    # A transient control-plane error does not prove the call stopped.
                    print(f"{job}: status check failed ({type(error).__name__}); retaining call ID", flush=True)
                    continue
                except Exception as error:
                    record(job, "failed", row["attempt"], row["call_id"], type(error).__name__)
                else:
                    state = "done" if result["returncode"] == 0 else "failed"
                    record(job, state, row["attempt"], row["call_id"],
                           result["stdout"] if state == "done" else (result["stderr"] or result["stdout"]))
                    print(f"{job}: {state}", flush=True)
            in_flight = sum(row["state"] == "started" for row in states.values())
            done = sum(row["state"] == "done" for row in states.values())
            print(f"{done}/{len(jobs)} completed, {in_flight} in flight", flush=True)
            for job, args in jobs.items():
                row = states.get(job, {"state": "new", "attempt": 0})
                if in_flight >= MAX_IN_FLIGHT:
                    break
                if row["state"] not in ("new", "failed") or row["attempt"] >= 2:
                    continue
                attempt = row["attempt"] + 1
                record(job, "submitting", attempt)
                call = function.spawn(args)
                record(job, "started", attempt, call.object_id)
                print(f"{job}: submitted {call.object_id}", flush=True)
                in_flight += 1
            if not in_flight:
                if done != len(jobs):
                    missing = [job for job in jobs if states[job]["state"] != "done"]
                    raise SystemExit(f"Incomplete after explicit retries: {missing}")
                return
            time.sleep(30)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launch", action="store_true", help="Submit or resume paid calls")
    parser.add_argument("--ledger", type=Path, default=HERE / "results/sve_debrief_calls.jsonl")
    parser.add_argument("--limit", type=int, choices=range(1, 49), default=48,
                        help="Limit to a plan prefix for a pilot, then resume the full plan")
    args = parser.parse_args()
    jobs = dict(itertools.islice(make_plan().items(), args.limit))
    if not args.launch:
        print(json.dumps(jobs, indent=2))
        return
    args.ledger.parent.mkdir(parents=True, exist_ok=True)
    run_plan(args.ledger, jobs)


if __name__ == "__main__":
    main()
