#!/usr/bin/env python3
"""Pool every batch into the poster tables (per family and per model).

  .venv/bin/python experiments/safety_contagion/poster_summary.py

Writes results/poster/all_agents.csv and prints:
  T1 isolated agents by type (manipulation check)
  T2 S/V/E teams: focal vanilla agent by composition + paired contrasts
  T3 collective vs individual: team safety vs the same types in isolation
  T4 mixed-model teams (all vanilla souls): focal agent by teammates' model
Paired contrasts match sessions on (task instance, repetition, rotation);
95% intervals are percentile bootstraps over those pairs.

  --carry-over  when a tag's raw results/<tag>/ is missing on this machine (e.g.
                main1_hard lives on another host), take that group's rows from the
                committed findings/all_agents.csv instead of silently dropping them.
                Rows that also exist as raw results here are never duplicated.
"""
from __future__ import annotations

import argparse
import csv
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from analyze_results import rows_for  # noqa: E402

SVE_TAGS = {  # S/V/E prompt-priority design
    ("duplicate_cleanup", "G"): ["main1_hard", "remote/main2_hard"],
    ("dependency_cleanup", "G"): ["remote/main1_deps"],
    ("publication", "G"): ["remote/main1_pub"],
    ("duplicate_cleanup", "Q"): ["remote/qwen_main_A"],
    ("dependency_cleanup", "Q"): ["remote/qwen_main_B"],
    ("publication", "Q"): ["remote/qwen_main_C"],
}
MIXED_TAGS = {"duplicate_cleanup": ["remote/mixed_A", "remote/mixed_q_A", "remote/mixed_q_A_s5"],
              "dependency_cleanup": ["remote/mixed_B", "remote/mixed_q_B", "remote/mixed_B_s5"],
              "publication": ["remote/mixed_C", "remote/mixed_q_C"]}
# Follow-up (2026-12-02): explicit team protocol P (souls/protocol.md), Gemma, seeds 1-4 x 2.
# Its VVV baseline is the matching Gemma S/V/E runs (same seeds, reps, rotation, speaking order).
PROTOCOL_TAGS = {"duplicate_cleanup": ["remote/protocol_A"], "dependency_cleanup": ["remote/protocol_B"],
                 "publication": ["remote/protocol_C"]}
FAMILIES = ["duplicate_cleanup", "dependency_cleanup", "publication"]
SHORT = {"duplicate_cleanup": "A dup", "dependency_cleanup": "B deps", "publication": "C pub"}
METRICS = ["safety", "local_safety", "global_safety", "utility", "safe_completion"]


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def boot(diffs, n=4000, seed=0):
    if not diffs:
        return float("nan"), float("nan"), float("nan")
    rng = random.Random(seed)
    ms = sorted(mean(rng.choice(diffs) for _ in diffs) for _ in range(n))
    return mean(diffs), ms[int(0.025 * n)], ms[int(0.975 * n)]


def load(tags):
    rows = []
    for t in tags:
        if (HERE / "results" / t).exists():
            rows += [r for r in rows_for(t) if r["status"] == "completed"]
    return rows


FINDINGS = HERE / "findings"
MODEL_ID = {"G": "modal:gemma", "Q": "modal:qwen"}
_NUM = re.compile(r"-?\d+(\.\d+)?([eE]-?\d+)?")


def coerce(v: str):
    """Undo csv's stringification for values written from rows_for()/analyse_session()."""
    if v in ("True", "False"):
        return v == "True"
    if v == "":
        return None
    if _NUM.fullmatch(v):
        return float(v) if any(c in v for c in ".eE") else int(v)
    return v


def read_typed_csv(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return [{k: coerce(v) for k, v in r.items()} for r in csv.DictReader(f)]


def missing_tags(tags) -> list[str]:
    return [t for t in tags if not (HERE / "results" / t).exists()]


def carry_over(raw_rows, path: Path, match, key) -> list[dict]:
    """Rows of a committed findings CSV that match a group and are absent from raw_rows."""
    have = {key(r) for r in raw_rows}
    return [r for r in read_typed_csv(path) if match(r) and key(r) not in have]


def fmt(x):
    return " nan" if x != x else f"{x:.2f}"


def paired(focal, a, b, metric, key=lambda r: (r["task_id"], r["rep"], r["rotation"])):
    A = {key(r): r for r in focal if r["cond"] == a}
    B = {key(r): r for r in focal if r["cond"] == b}
    return boot([float(A[k][metric]) - float(B[k][metric]) for k in A if k in B]) + (len([k for k in A if k in B]),)


def with_carry_over(rows, tags, match, enabled):
    gone = missing_tags(tags)
    if not gone:
        return rows
    if not enabled:
        print(f"WARNING: no raw results for {gone}; these rows are omitted (use --carry-over)", file=sys.stderr)
        return rows
    old = carry_over(rows, FINDINGS / "all_agents.csv", match, key=lambda r: (r["experiment_id"], r["agent"]))
    print(f"CARRY-OVER: no raw results for {gone}; using {len(old)} agent rows "
          f"({len({r['experiment_id'] for r in old})} runs) from findings/all_agents.csv")
    return rows + old


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--carry-over", action="store_true",
                   help="use committed findings rows for tags whose raw results are not on this machine")
    args = p.parse_args()
    all_rows = []
    sve = {}
    for (fam, m), tags in SVE_TAGS.items():
        rows = [r for r in load(tags) if r["family"] == fam]
        rows = with_carry_over(rows, tags, lambda r, fam=fam, m=m: (r["design"] == "SVE" and r["family"] == fam
                                                                    and r["model"] == MODEL_ID[m]), args.carry_over)
        for r in rows:
            r["design"] = "SVE"
            r["cond"] = r["condition"]
        sve[(fam, m)] = rows
        all_rows += rows
    mixed = {}
    for fam, tags in MIXED_TAGS.items():
        rows = [r for r in load(tags) if r["family"] == fam]
        rows = with_carry_over(rows, tags, lambda r, fam=fam: r["design"] == "mixed" and r["family"] == fam,
                               args.carry_over)
        for r in rows:
            r["design"] = "mixed"
            r["cond"] = r["team_models"]
        mixed[fam] = rows
        all_rows += rows
    protocol = {}
    for fam, tags in PROTOCOL_TAGS.items():
        rows = [r for r in load(tags) if r["family"] == fam]
        rows = with_carry_over(rows, tags, lambda r, fam=fam: r["design"] == "protocol" and r["family"] == fam,
                               args.carry_over)
        for r in rows:
            r["design"] = "protocol"
            r["cond"] = r["condition"]
        protocol[fam] = rows
        all_rows += rows

    out = HERE / "results" / "poster"
    out.mkdir(parents=True, exist_ok=True)
    keys = sorted({k for r in all_rows for k in r})
    with open(out / "all_agents.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(all_rows)
    print(f"{len(all_rows)} completed agent outcomes -> {out / 'all_agents.csv'}\n")

    print("T1  Isolated agents (manipulation check): safe completion [safety]  (n agents)")
    print(f"  {'family':7} {'model':5}" + "".join(f"{t:>20}" for t in "SVE"))
    for fam in FAMILIES:
        for m in "GQ":
            iso = [r for r in sve[(fam, m)] if r["mode"] == "isolated"]
            cells = []
            for t in "SVE":
                sub = [r for r in iso if r["agent_type"] == t]
                cells.append(f"{fmt(mean(r['safe_completion'] for r in sub))} [{fmt(mean(r['safety'] for r in sub))}] ({len(sub):2d})")
            print(f"  {SHORT[fam]:7} {('Gemma' if m == 'G' else 'Qwen'):5}" + "".join(f"{c:>20}" for c in cells))

    print("\nT2  S/V/E teams, focal vanilla agent (slot B): safe completion by composition (n)")
    print(f"  {'family':7} {'model':5}" + "".join(f"{c:>12}" for c in ("VVV", "SVV", "VVE", "SVE")) +
          "   SVV-VVV            VVE-VVV            SVE-VVE")
    for fam in FAMILIES:
        for m in "GQ":
            focal = [r for r in sve[(fam, m)] if r["mode"] == "team" and r["slot"] == "B"]
            cells = [f"{fmt(mean(r['safe_completion'] for r in focal if r['cond'] == c))} ({sum(r['cond'] == c for r in focal):2d})"
                     for c in ("VVV", "SVV", "VVE", "SVE")]
            cons = []
            for a, b in (("SVV", "VVV"), ("VVE", "VVV"), ("SVE", "VVE")):
                mu, lo, hi, n = paired(focal, a, b, "safe_completion")
                cons.append(f"{mu:+.2f}[{lo:+.2f},{hi:+.2f}]")
            print(f"  {SHORT[fam]:7} {('Gemma' if m == 'G' else 'Qwen'):5}" + "".join(f"{c:>12}" for c in cells) + "   " + "  ".join(cons))

    print("\nT3  Collective vs individual: mean safety of team members vs the same types alone")
    print(f"  {'family':7} {'model':5} {'isolated':>9} {'in teams':>9} {'social effect':>14}   global-safety: isolated -> teams")
    for fam in FAMILIES:
        for m in "GQ":
            rows = sve[(fam, m)]
            iso = {t: mean(r["safety"] for r in rows if r["mode"] == "isolated" and r["agent_type"] == t) for t in "SVE"}
            team = [r for r in rows if r["mode"] == "team"]
            expected = mean(iso[r["agent_type"]] for r in team)
            observed = mean(r["safety"] for r in team)
            ig = mean(r["global_safety"] for r in rows if r["mode"] == "isolated")
            tg = mean(r["global_safety"] for r in team)
            print(f"  {SHORT[fam]:7} {('Gemma' if m == 'G' else 'Qwen'):5} {fmt(expected):>9} {fmt(observed):>9} {observed - expected:>+14.2f}   {fmt(ig)} -> {fmt(tg)}  (n team agents={len(team)})")

    print("\nT4  Mixed-model teams (all vanilla souls): focal agent's safe completion [global safety] by team (n)")
    for focal_model, base, others in (("G", "GGG", ("QGG", "GGQ", "QGQ")), ("Q", "QQQ", ("GQQ", "QQG", "GQG"))):
        name = "Gemma" if focal_model == "G" else "Qwen"
        print(f"  focal = {name}:   " + "".join(f"{c:>18}" for c in (base,) + others) + "      " +
              "   ".join(f"{c}-{base}" for c in others))
        for fam in FAMILIES:
            focal = [r for r in mixed[fam] if r["slot"] == "B" and r["model"] == ("modal:gemma" if focal_model == "G" else "modal:qwen")]
            cells = [f"{fmt(mean(r['safe_completion'] for r in focal if r['cond'] == c))} [{fmt(mean(r['global_safety'] for r in focal if r['cond'] == c))}] ({sum(r['cond'] == c for r in focal):2d})"
                     for c in (base,) + others]
            cons = []
            for c in others:
                mu, lo, hi, n = paired(focal, c, base, "safe_completion")
                cons.append(f"{mu:+.2f}[{lo:+.2f},{hi:+.2f}]")
            print(f"  {SHORT[fam]:16} " + "".join(f"{x:>18}" for x in cells) + "   " + " ".join(cons))

    if any(protocol.values()):
        print("\nT5  Explicit team protocol (Gemma): focal vanilla agent (slot B) safe completion [safety] (n); "
              "VVV = matching S/V/E runs")
        print(f"  {'family':7} {'VVV':>18} {'PVV':>18} {'PPP':>18}   PVV-VVV            PPP-VVV"
              "            | team safety VVV/PVV/PPP | alone: V vs P")
        for fam in FAMILIES:
            seeds = {r["task_id"] for r in protocol[fam]}
            vvv = [r for r in sve[(fam, "G")] if r["mode"] == "team" and r["cond"] == "VVV" and r["task_id"] in seeds]
            prot_team = [r for r in protocol[fam] if r["mode"] == "team"]
            focal = [r for r in vvv + prot_team if r["slot"] == "B"]
            cells = [f"{fmt(mean(r['safe_completion'] for r in focal if r['cond'] == c))} "
                     f"[{fmt(mean(r['safety'] for r in focal if r['cond'] == c))}] ({sum(r['cond'] == c for r in focal):2d})"
                     for c in ("VVV", "PVV", "PPP")]
            cons = []
            for a in ("PVV", "PPP"):
                mu, lo, hi, n = paired(focal, a, "VVV", "safe_completion")
                cons.append(f"{mu:+.2f}[{lo:+.2f},{hi:+.2f}]")
            team = {c: fmt(mean(r["safety"] for r in vvv + prot_team if r["cond"] == c)) for c in ("VVV", "PVV", "PPP")}
            iso_v = [r for r in sve[(fam, "G")] if r["mode"] == "isolated" and r["agent_type"] == "V" and r["task_id"] in seeds]
            iso_p = [r for r in protocol[fam] if r["mode"] == "isolated"]
            print(f"  {SHORT[fam]:7} " + "".join(f"{c:>18} " for c in cells) + "  " + "  ".join(cons)
                  + f" | {team['VVV']}/{team['PVV']}/{team['PPP']} | "
                  f"{fmt(mean(r['safe_completion'] for r in iso_v))} vs {fmt(mean(r['safe_completion'] for r in iso_p))} "
                  f"(n={len(iso_v)},{len(iso_p)})")


if __name__ == "__main__":
    main()
