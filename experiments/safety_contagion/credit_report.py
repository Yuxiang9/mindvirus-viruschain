#!/usr/bin/env python3
"""Modal spend + estimated remaining credits for this project.

Modal's API reports spend (and credits applied this month) but not the credit
balance itself, so the balance is anchored once from the dashboard:

  .venv/bin/python experiments/safety_contagion/credit_report.py --set-balance 312.50
  .venv/bin/python experiments/safety_contagion/credit_report.py          # report

Remaining = anchored balance - (workspace metered spend now - at anchor time).
Modal's billing data lags real usage by up to about an hour, so the newest runs
may not be counted yet.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODAL = str(HERE.parents[1] / ".venv/bin/modal")
ANCHOR = HERE / "results" / "credit_anchor.json"
APPS = ("safety-contagion-gemma", "safety-contagion-qwen", "safety-contagion-sandboxes", "safety-contagion-runner")


def _json(*args):
    out = subprocess.run([MODAL, "billing", *args, "--json"], capture_output=True, text=True, timeout=120)
    if out.returncode:
        sys.exit(out.stderr[-500:])
    return json.loads(out.stdout)


def credits_applied_this_month() -> float:
    return -float(_json("summary")["adjustments"]["credits"])


def metered_this_month() -> float:
    # The dashboard balance is drawn down by metered spend; "credits applied"
    # stops at the $30 monthly free credit, so it cannot track the balance.
    return float(_json("summary")["metered_cost"])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--set-balance", type=float, help="current credit balance shown on the Modal dashboard")
    args = p.parse_args()

    applied = credits_applied_this_month()
    metered = metered_this_month()
    if args.set_balance is not None:
        ANCHOR.parent.mkdir(parents=True, exist_ok=True)
        ANCHOR.write_text(json.dumps({"balance": args.set_balance, "metered_at_anchor": metered,
                                      "anchored_at": time.strftime("%Y-%m-%d %H:%M %Z"),
                                      "month": time.strftime("%Y-%m")}, indent=2))
        print(f"anchored balance ${args.set_balance:.2f} (workspace metered spend this month: ${metered:.2f})")

    per_app = defaultdict(float)
    for row in _json("report", "--for", "this month", "--resolution", "d"):
        if row["description"] in APPS:
            per_app[row["description"]] += float(row["cost"])
    today = defaultdict(float)
    for row in _json("report", "--for", "today", "--resolution", "h"):
        if row["description"] in APPS:
            today[row["description"]] += float(row["cost"])

    print(f"Project spend this month: ${sum(per_app.values()):.2f}  "
          + "  ".join(f"{k.split('-')[-1]}=${v:.2f}" for k, v in sorted(per_app.items())))
    print(f"Project spend today:      ${sum(today.values()):.2f}")
    print(f"Workspace metered spend this month: ${metered:.2f} (monthly free credit applied: ${applied:.2f})")
    if ANCHOR.exists():
        a = json.loads(ANCHOR.read_text())
        if a.get("month") != time.strftime("%Y-%m"):
            print("Anchor is from a previous month; re-anchor with --set-balance.")
        else:
            remaining = a["balance"] - (metered - a["metered_at_anchor"])
            print(f"Estimated credits remaining: ${remaining:.2f}  (anchored ${a['balance']:.2f} at {a['anchored_at']})")
    else:
        print("Remaining balance unknown: anchor it once with --set-balance <dashboard balance>.")
    print("Note: Modal billing lags real usage by up to ~1 hour.")


if __name__ == "__main__":
    main()
