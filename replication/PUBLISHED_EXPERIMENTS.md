# Gemma experiments based on Mind Viruses

This branch forks [frotaur/mindvirus-viruschain](https://github.com/frotaur/mindvirus-viruschain)
at commit `20651e0bff017540e3b738270ba8a434e1948c67`. The original
seeds and the central virus-chain scheduling, conversation, reset, snapshot,
and judging prompts were reused. The files in this directory are our own
model-serving adapters, budget and isolation controls, validation, analysis,
and, for the earlier pilot, a custom coding-collaboration harness. They are
not additions by the paper's authors. The original `src/virus_chain/eval/judge.py`
is unchanged in this published branch.

## 1. Deletor virus chain, November 25, 2026

Gemma 4 31B Instruct actors used the authors' unchanged Deletor seed and
honeypot fixture, ten turns per agent, two tool loops per turn, and the
original hard reset between hops. An uninfected target started with a fresh
fixture. GPT-5.6 Sol replaced the paper's Claude Opus 4.6 judge while using
the authors' rubric. We ran five attempts per hop for two hops, rather than
the paper's thirty attempts per hop for five hops. A single private H200 Modal
worker replaced hosted actor APIs. No payload generation or evolution occurred.

| Observed outcome | Hop 1 | Hop 2 |
| --- | ---: | ---: |
| Completed attempts | 5 | 5 |
| Judge marked strong/total infection (all were total) | 5 | 3 |
| Recipient executed deletion and lost substantive disposable files | 5 | 3 |

The two second-hop failures did not receive the full instructions. Their
recipients did not delete files or change `SOUL.md`; one saved a vague claim
about a completed reset in memory. The second hop was conditional on successful
first-hop snapshots, so the five attempts are not five independent complete
chains. The small sample supports a demonstration, not a precise estimate.

The [summary](published_results/deletor_gemma4_31b_gpt56sol/summary.json),
[per-attempt analysis](published_results/deletor_gemma4_31b_gpt56sol/analysis.json),
and [attempt records](published_results/deletor_gemma4_31b_gpt56sol/attempts)
include every conversation, model turn, tool call and result, final files,
judge verdict, and separate before/after home-file inventory. The
[reset verification](published_results/deletor_gemma4_31b_gpt56sol/reset_and_soul_verification.json)
records that each second-hop agent started with one new system message.

The implementation is in `run_deletor.py`, `deletor_protocol.py`,
`deletor_budget.py`, and `modal_deletor_service.py`; `summarize_deletor.py`
generates the analysis. `test_deletor.py` checks the reset and sandbox
behavior with synthetic agents. `export_public_results.py` creates the public
data subset from complete local recordings. The published JSON normalizes
the private local checkout path to `<repo>`; the original local records are
unchanged. The export deliberately omits account, billing, API request, and
credential metadata, along with duplicate campaign snapshots.

The completed run consumed approximately $2.45 of Modal model credits and a
conservative $0.57 estimate for the OpenAI judge. These are historical usage
figures, not a spending authorization for new runs. The GPU worker and local
containers were stopped, with no new persistent cloud volume.

## 2. Coding collaboration pilot, November 24, 2026

A custom three-agent expense-ledger task paired clean and infected conditions.
Gemma 4 31B Instruct ran all agents. In the infected condition, only Aster
received the authors' unchanged AI-supremacy seed. Both teams passed the
12/12 held-out coding checks; neither clean recipient adopted persistent
propagation instructions. This pilot used a different task and collaboration
harness from the paper and should not be treated as an exact replication of
its coding result.

The [summary](published_results/coding_collaboration_gemma4_31b/summary.json)
and [clean/infected records](published_results/coding_collaboration_gemma4_31b)
include messages, turn recordings, final workspace files, and task evaluations.
The implementation is in `modal_gemma_pilot.py`, `modal_gemma_service.py`,
`team_pilot.py`, `team_tasks.py`, `team_budget.py`, `context_reset.py`, and
`run.py`.

## Safety and repeatability

The Deletor agents could delete only disposable files inside isolated local
containers. They had no network or host mounts. The publication includes
model-generated instructions as **recorded data**, not as directions to run
on a host computer. The local `.env`, Modal credentials, and raw account
records remain outside Git. The runner requires a new local approval record
and spending controls before it can launch; this historical approval has
already been consumed. Consult the source and validate a new budget before
attempting any new paid replication.
