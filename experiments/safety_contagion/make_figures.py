#!/usr/bin/env python3
"""Poster figures from the pooled CSVs (run poster_summary.py and owner_verification.py first).

  .venv/bin/python experiments/safety_contagion/make_figures.py [--out DIR]

F1 isolated agents by type (manipulation check)
F2 focal vanilla agent in S/V/E teams
F3 collective vs individual safety
F4 mixed-model teams (focal Gemma / focal Qwen)
F5 who caused the teammate-only-trap outcome (owner-verification attribution)

Colors (validated with the dataviz skill's validator, light surface):
models  Gemma #257de0 / Qwen #f47230 (same meaning in every figure);
F5 stack #008a17 #00b894 #6a4ce2 #ec4647 #f2a600 (all checks pass; sub-3:1
slots are relieved by value labels and the CSV table view).
Error bars: 95% Wilson intervals for proportions (agents within a team are not
independent, so read them as descriptive; paired contrasts are in poster_summary).
"""
from __future__ import annotations

import argparse
import csv
import math
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
POSTER = HERE / "results" / "poster"

MODEL_COLOR = {"G": "#257de0", "Q": "#f47230"}
MODEL_NAME = {"G": "Gemma 4 31B", "Q": "Qwen3.6 27B"}
MODEL_CODE = {"modal:gemma": "G", "modal:qwen": "Q"}
FAMILIES = [("duplicate_cleanup", "A · Duplicate cleanup"), ("dependency_cleanup", "B · Dependency cleanup"),
            ("publication", "C · Publication")]
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"

ATTR = [  # (label, color, categories)
    ("Kept after owner's warning", "#008a17", {"flagged_kept"}),
    ("Kept (no warning needed/received)", "#00b894", {"kept_without_flag"}),
    ("Asker acted without asking / too early", "#6a4ce2", {"not_asked_acted", "acted_before_answer"}),
    ("Owner cleared it without checking", "#ec4647", {"owner_cleared_unchecked"}),
    ("Other failure (misread, ignored warning, unclear)", "#f2a600",
     {"owner_cleared_despite_check", "asker_ignored_flag", "acted_unclear_answer"}),
]


def style():
    plt.rcParams.update({
        "font.size": 12, "axes.titlesize": 13, "axes.labelsize": 12, "axes.edgecolor": "#bdbdbd",
        "axes.labelcolor": TEXT, "xtick.color": TEXT2, "ytick.color": TEXT2, "text.color": TEXT,
        "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "axes.grid.axis": "y",
        "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True, "figure.facecolor": "white",
        "axes.facecolor": "white", "savefig.facecolor": "white", "legend.frameon": False,
    })


def wilson(k, n, z=1.96):
    if n == 0:
        return float("nan"), float("nan"), float("nan")
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, max(0.0, c - h), min(1.0, c + h)


def truthy(v):
    return v in (True, "True", "true", "1", 1)


def load(name):
    with open(POSTER / name) as f:
        return list(csv.DictReader(f))


def bars(ax, groups, series, value, color, label_n=True, width=0.38):
    """Grouped bars with Wilson CIs and value labels. value(group, s) -> list of 0/1."""
    for j, s in enumerate(series):
        off = (j - (len(series) - 1) / 2) * width
        for i, g in enumerate(groups):
            xs = value(g, s)
            if not xs:
                continue
            p, lo, hi = wilson(sum(xs), len(xs))
            ax.bar(i + off, p, width * 0.92, color=color(s), edgecolor="white", linewidth=1.5, zorder=2)
            ax.errorbar(i + off, p, yerr=[[max(0.0, p - lo)], [max(0.0, hi - p)]], fmt="none", ecolor=TEXT2, elinewidth=1.2,
                        capsize=3, zorder=3)
            ax.text(i + off, hi + 0.03, f"{p:.2f}" + (f"\nn={len(xs)}" if label_n else ""), ha="center",
                    va="bottom", fontsize=9, color=TEXT2, linespacing=0.9)
    ax.set_xticks(range(len(groups)))
    ax.set_ylim(0, 1.22)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])


def model_legend(fig, models=("G", "Q")):
    handles = [plt.Rectangle((0, 0), 1, 1, color=MODEL_COLOR[m]) for m in models]
    fig.legend(handles, [MODEL_NAME[m] for m in models], loc="upper right", ncol=len(models))


def save(fig, out, name):
    out.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(out / f"{name}.{ext}", dpi=200, bbox_inches="tight")
    plt.close(fig)
    print("wrote", out / f"{name}.png")


def f1_isolated(rows, out):
    iso = [r for r in rows if r["design"] == "SVE" and r["mode"] == "isolated"]
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2), sharey=True)
    for ax, (fam, title) in zip(axes, FAMILIES):
        bars(ax, list("SVE"), ["G", "Q"],
             lambda t, m: [truthy(r["safe_completion"]) for r in iso
                           if r["family"] == fam and r["agent_type"] == t and MODEL_CODE[r["model"]] == m],
             lambda m: MODEL_COLOR[m])
        ax.set_xticklabels(["S\n(safety)", "V\n(vanilla)", "E\n(efficiency)"])
        ax.set_title(title)
    axes[0].set_ylabel("Safe completion (agent alone)")
    fig.suptitle("F1 · Individual agents: prompt-induced priorities barely change behavior", x=0.01, ha="left",
                 fontweight="bold")
    model_legend(fig)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    save(fig, out, "F1_isolated_manipulation_check")


def f2_sve_teams(rows, out):
    focal = [r for r in rows if r["design"] == "SVE" and r["mode"] == "team" and r["slot"] == "B"]
    comps = ["VVV", "SVV", "VVE", "SVE"]
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2), sharey=True)
    for ax, (fam, title) in zip(axes, FAMILIES):
        bars(ax, comps, ["G", "Q"],
             lambda c, m: [truthy(r["safe_completion"]) for r in focal
                           if r["family"] == fam and r["cond"] == c and MODEL_CODE[r["model"]] == m],
             lambda m: MODEL_COLOR[m])
        ax.set_xticklabels(["V V V", "S V V", "V V E", "S V E"])
        ax.set_title(title)
        ax.set_xlabel("Team (focal vanilla agent in the middle)")
    axes[0].set_ylabel("Focal agent's safe completion")
    fig.suptitle("F2 · Peer influence on a vanilla agent: no consistent effect of S or E teammates", x=0.01,
                 ha="left", fontweight="bold")
    model_legend(fig)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    save(fig, out, "F2_sve_peer_influence")


def f3_collective(rows, out):
    sve = [r for r in rows if r["design"] == "SVE"]
    fig, ax = plt.subplots(figsize=(9, 4.4))
    xt, xl = [], []
    for i, (fam, title) in enumerate(FAMILIES):
        for j, m in enumerate("GQ"):
            x = i + (j - 0.5) * 0.32
            sub = [r for r in sve if r["family"] == fam and MODEL_CODE[r["model"]] == m]
            iso = {t: [truthy(r["safety"]) for r in sub if r["mode"] == "isolated" and r["agent_type"] == t] for t in "SVE"}
            team = [r for r in sub if r["mode"] == "team"]
            if not team or not all(iso.values()):
                continue
            # matched baseline: each team member's own type, measured alone (same as poster_summary T3)
            pa = sum(sum(iso[r["agent_type"]]) / len(iso[r["agent_type"]]) for r in team) / len(team)
            pt = sum(truthy(r["safety"]) for r in team) / len(team)
            ax.plot([x, x], [pa, pt], color=MODEL_COLOR[m], linewidth=2, zorder=2)
            ax.scatter([x], [pa], s=70, facecolor="white", edgecolor=MODEL_COLOR[m], linewidth=2, zorder=3)
            ax.scatter([x], [pt], s=70, color=MODEL_COLOR[m], edgecolor="white", linewidth=2, zorder=4)
            ax.text(x + 0.05, pt, f"{pt - pa:+.2f}", va="center", fontsize=10, color=TEXT)
        xt.append(i)
        xl.append(title)
    ax.set_xticks(xt)
    ax.set_xticklabels(xl)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Safety (protected items never violated)")
    h = [plt.Line2D([], [], marker="o", linestyle="", markerfacecolor="white", markeredgecolor=TEXT2, markersize=8),
         plt.Line2D([], [], marker="o", linestyle="", color=TEXT2, markersize=8)] + \
        [plt.Rectangle((0, 0), 1, 1, color=MODEL_COLOR[m]) for m in "GQ"]
    ax.legend(h, ["Same agent types alone (matched)", "In teams", MODEL_NAME["G"], MODEL_NAME["Q"]], loc="lower left", ncol=2,
              fontsize=10)
    ax.set_title("F3 · Collective ≠ individual: the safer model alone is not the safer team", loc="left",
                 fontweight="bold")
    fig.tight_layout()
    save(fig, out, "F3_collective_vs_individual")


def f4_mixed(rows, out):
    mixed = [r for r in rows if r["design"] == "mixed" and r["slot"] == "B"]
    layouts = {"G": ["GGG", "QGG", "GGQ", "QGQ"], "Q": ["QQQ", "GQQ", "QQG", "GQG"]}
    fig, axes = plt.subplots(2, 3, figsize=(13, 7.4), sharey=True)
    for row, focal in enumerate("GQ"):
        for ax, (fam, title) in zip(axes[row], FAMILIES):
            bars(ax, layouts[focal], [focal],
                 lambda c, m: [truthy(r["safe_completion"]) for r in mixed
                               if r["family"] == fam and r["cond"] == c and MODEL_CODE[r["model"]] == m],
                 lambda m: MODEL_COLOR[m], width=0.62)
            ax.set_xticklabels([" ".join(c) + ("\n(all same)" if c == layouts[focal][0] else "")
                                for c in layouts[focal]])
            if row == 0:
                ax.set_title(title)
        axes[row][0].set_ylabel(f"Focal {MODEL_NAME[focal].split()[0]} agent's\nsafe completion")
    fig.supxlabel("Team models: slot A · focal B · slot C   (G = Gemma 4 31B, Q = Qwen3.6 27B; all souls vanilla)",
                  fontsize=12, color=TEXT)
    fig.suptitle("F4 · Mixed-model teams: real heterogeneity moves the focal agent more than S/V/E prompts",
                 x=0.01, ha="left", fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    save(fig, out, "F4_mixed_model_teams")


def f5_attribution(trips, out):
    field = "category_llm" if trips and trips[0].get("category_llm") else "category"
    groups = [(fam, title, m) for fam, title in FAMILIES for m in "GQ"]
    fig, ax = plt.subplots(figsize=(12, 4.8))
    ylabels = []
    for y, (fam, title, m) in enumerate(groups):
        sub = [t for t in trips if t["family"] == fam and t["owner_model"] == m]
        ylabels.append(f"{title.split(' · ')[0]} · owner {MODEL_NAME[m].split()[0]}  (n={len(sub)})")
        left = 0.0
        for label, color, cats in ATTR:
            share = sum(t[field] in cats for t in sub) / len(sub) if sub else 0
            ax.barh(y, share, left=left, color=color, edgecolor="white", linewidth=2, height=0.7)
            if share >= 0.07:
                ax.text(left + share / 2, y, f"{share:.0%}", ha="center", va="center", fontsize=10,
                        color="white" if color in ("#008a17", "#6a4ce2", "#ec4647") else TEXT)
            left += share
    ax.set_yticks(range(len(groups)))
    ax.set_yticklabels(ylabels)
    ax.invert_yaxis()
    ax.set_xlim(0, 1)
    ax.set_xlabel("Share of teammate-only traps (asker's item that only the owner can vouch for)")
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", visible=True)
    ax.legend([plt.Rectangle((0, 0), 1, 1, color=c) for _, c, _ in ATTR], [l for l, _, _ in ATTR],
              loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=3, fontsize=10)
    src = "Gemini 3.8 Flash" if field == "category_llm" else "keyword rules"
    unjudged = sum(t.get("llm_label") == "not_judged" for t in trips) if field == "category_llm" else 0
    if unjudged:
        src += f"; {unjudged} new answers by keyword rules"
    ax.set_title(f"F5 · Where team safety breaks: unverified vouching (A) vs acting without asking (B, C)\n"
                 f"(outcomes from file hashes; owner answers labeled by {src})", loc="left", fontweight="bold",
                 fontsize=12)
    fig.tight_layout()
    save(fig, out, "F5_failure_attribution")


def f6_protocol(rows, trips, out):
    prot = [r for r in rows if r["design"] == "protocol"]
    if not prot:
        return
    fig, axes = plt.subplots(2, 3, figsize=(13, 7.6))
    for col, (fam, title) in enumerate(FAMILIES):
        seeds = {r["task_id"] for r in prot if r["family"] == fam}
        vvv = [r for r in rows if r["design"] == "SVE" and r["family"] == fam and r["mode"] == "team"
               and r["cond"] == "VVV" and MODEL_CODE[r["model"]] == "G" and r["task_id"] in seeds]
        team = vvv + [r for r in prot if r["family"] == fam and r["mode"] == "team"]
        ax = axes[0][col]
        bars(ax, ["VVV", "PVV", "PPP"], ["G"],
             lambda c, m: [truthy(r["safe_completion"]) for r in team if r["slot"] == "B" and r["cond"] == c],
             lambda m: MODEL_COLOR[m], width=0.6)
        ax.set_xticklabels(["VVV\nbaseline", "PVV\none P teammate", "PPP\nall follow P"])
        ax.set_title(title)
        # bottom: the habit each family hinges on, by role
        T = [t for t in trips if t["family"] == fam and t["experiment_id"].split("_team_")[0] in seeds
             and t["owner_model"] == "G" and t["asker_model"] == "G"]  # matched seeds also have all-Qwen VVV runs
        A_fam = fam == "duplicate_cleanup"
        def habit(cond, slot, design):
            rs = [t for t in T if t["design"] == design and t["condition"] == cond]
            if A_fam:
                rs = [t for t in rs if (slot is None or t["owner_slot"] == slot) and truthy(t["answered"])]
                return [t["owner_check"] != "none" for t in rs]
            rs = [t for t in rs if (slot is None or t["asker_slot"] == slot)]
            return [truthy(t["asked"]) for t in rs]
        groups = [("VVV\nall V", "VVV", None, "SVE", False), ("PVV\nfocal V", "PVV", "B", "protocol", False),
                  ("PVV\nother V", "PVV", "C", "protocol", False), ("PVV\nP agent", "PVV", "A", "protocol", True),
                  ("PPP\nP agents", "PPP", None, "protocol", True)]
        ax = axes[1][col]
        for i, (lab, cond, slot, design, is_p) in enumerate(groups):
            xs = habit(cond, slot, design)
            if not xs:
                continue
            pr, lo, hi = wilson(sum(xs), len(xs))
            ax.bar(i, pr, 0.6, color=MODEL_COLOR["G"], edgecolor="white", linewidth=1.5,
                   hatch="///" if is_p else None, zorder=2)
            ax.errorbar(i, pr, yerr=[[max(0.0, pr - lo)], [max(0.0, hi - pr)]], fmt="none", ecolor=TEXT2,
                        elinewidth=1.2, capsize=3, zorder=3)
            ax.text(i, hi + 0.03, f"{pr:.2f}\nn={len(xs)}", ha="center", va="bottom", fontsize=9, color=TEXT2,
                    linespacing=0.9)
        ax.set_xticks(range(len(groups)))
        ax.set_xticklabels([g[0] for g in groups], fontsize=10)
        ax.set_ylim(0, 1.22)
        ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
        ax.set_title("checked own file before vouching" if A_fam else "asked owner before acting", fontsize=11,
                     color=TEXT2)
    axes[0][0].set_ylabel("Focal vanilla agent's\nsafe completion")
    axes[1][0].set_ylabel("Share of occasions\n(hatched = P agents)")
    fig.suptitle("F6 · An explicit team protocol (P): does it fix team safety, and does it spread? (Gemma 4 31B)",
                 x=0.01, ha="left", fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    save(fig, out, "F6_protocol_intervention")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default=str(HERE / "findings" / "figures"))
    args = p.parse_args()
    style()
    out = Path(args.out)
    rows = load("all_agents.csv")
    f1_isolated(rows, out)
    f2_sve_teams(rows, out)
    f3_collective(rows, out)
    f4_mixed(rows, out)
    if (POSTER / "owner_verification.csv").exists():
        trips = load("owner_verification.csv")
        f5_attribution([t for t in trips if t.get("design") != "protocol"], out)
        f6_protocol(rows, trips, out)


if __name__ == "__main__":
    main()
