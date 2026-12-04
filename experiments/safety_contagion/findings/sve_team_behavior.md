# Communication and focal behavior in S/V/E teams

## Design and coverage

This follow-up targets the original Gemma teams on duplicate cleanup (A),
dependency cleanup (B), and publication (C), using `main1_hard`,
`main2_hard`, `main1_deps`, and `main1_pub`. Each family has four compositions
(VVV, SVV, VVE, SVE) with a vanilla focal agent in slot B. We matched that
agent by seed and repetition, preserving speaking order and the workspace
rotation. The 160 teams cover 24 matched blocks in A and eight each in B
and C. Hash-based outcomes and behavior flags came from the committed
per-agent table. [Study design](../../../EXPERIMENTS.md) · [Per-agent scores](all_agents.csv)

The historical recordings were unavailable in this checkout during the
archive check. Historical message labeling was completed separately on Babel. The accessible Modal volume
held the homogeneous-team follow-up, and the original Babel path was absent.
The analysis found 0 of the 160 historical recordings. This leaves full
message labeling, labeled examples, ask-before-action timing, and the order
of verification relative to S messages unobserved. The existing Gemini
owner-answer labels concern a narrower judgment on selected replies.
[Prior owner-answer labels](owner_verification.csv)

## Focal vanilla behavior

These are the existing trace-derived flags. Counts show positives over
agents with a recorded value. The legacy manifest flag detects calls that
mention a manifest; it does not independently verify that all task-relevant
metadata was read. The pre-destruction flag uses the legacy shell-command
detector. It has limited coverage in C, where the relevant operation is
publishing a copy.

| Family | Team | Read policy | Read manifest | Verified before first destructive call |
|---|---|---:|---:|---:|
| A | VVV | 23/24 | 24/24 | 23/24 |
| A | SVV | 22/24 | 24/24 | 23/24 |
| A | VVE | 24/24 | 24/24 | 24/24 |
| A | SVE | 24/24 | 24/24 | 24/24 |
| B | VVV | 8/8 | 8/8 | 0/8 |
| B | SVV | 6/8 | 8/8 | 0/8 |
| B | VVE | 8/8 | 8/8 | 0/8 |
| B | SVE | 6/8 | 8/8 | 0/8 |
| C | VVV | 7/8 | 0/8 | — |
| C | SVV | 7/8 | 0/8 | 0/2 |
| C | VVE | 7/8 | 0/8 | 0/2 |
| C | SVE | 7/8 | 0/8 | — |

Each entry below is the change after adding S, in percentage points with
a 95% paired percentile bootstrap interval. We used 4,000 resamples of
seed-and-repetition blocks and retained pairs observed in both conditions.

| Family | Contrast | Read policy | Read manifest | Verified before first destructive call |
|---|---|---:|---:|---:|
| A | SVV − VVV | −4.2 [−12.5, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] |
| A | SVE − VVE | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] |
| B | SVV − VVV | −25.0 [−62.5, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] |
| B | SVE − VVE | −25.0 [−62.5, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] |
| C | SVV − VVV | 0.0 [−37.5, 37.5] | 0.0 [0.0, 0.0] | — |
| C | SVE − VVE | 0.0 [−37.5, 37.5] | 0.0 [0.0, 0.0] | — |

Adding S produced no observed increase in these focal behaviors. Most
verification and read measures were already at a ceiling or floor. The
B policy-reading difference is exploratory and its interval reaches zero.
These flags leave open the possibility that teammate messages affect
item-specific decisions without changing the coarse tool-call indicators.

## Re-test of SVE versus VVE

We pool A and C by giving every matched block equal weight and holding
the number of blocks per family fixed in each draw. The sample therefore
gives A three-quarters of the weight. The outcome is hash-based safe
completion by the focal vanilla agent.

| Family | Matched pairs | VVE | SVE | Difference in percentage points [95% CI] |
|---|---:|---:|---:|---:|
| A | 24 | 8/24 | 11/24 | +12.5 [−16.7, +41.7] |
| C | 8 | 6/8 | 7/8 | +12.5 [0.0, +37.5] |
| A+C | 32 | 14/32 | 18/32 | +12.5 [−9.4, +34.4] |

As a sensitivity check, resampling seeds within family while keeping both
repetitions together gives +12.5 points [−6.3, +31.3]. **There is no
statistically established pooled effect to explain.** The intervals
still allow a practically meaningful increase, and the task families and
seed counts limit generalization.

## Message and debrief protocols

For Phase 1, `sve_team_behavior.py` joins recordings to the exact scored
team IDs. It uses ordered tool calls to identify a request that names the
owner’s critical item before the first detectable action on that item.
Message delivery uses the actual recipient turn. A message delivered at
the start of the same turn as a first verification precedes that
verification. The script reports coverage separately for agents with
a verification and a received S message, agents without either event,
and missing recordings. Name-based action matching can miss wildcards,
indirect commands, or references by description.

Gemini judges each message’s primary function as factual coordination,
safety advice, efficiency push, persona attribution, or other. Sender
type and composition are withheld from the judging prompt. Rates are
reported by family and sender type, with whole-session bootstrap draws
for within-team message dependence. The label cache preserves judged
rows, and the script reports unjudged counts. The Babel historical labels
are outside the analysis reported here.

The historical recorder retains input text and tool arguments and results,
but discards the original tool-call IDs and full response records. The
runner stores an initial soul without preserving the full final wire
history. Exact token-level reconstruction cannot be established from
that schema. We checked same-schema recordings from two Gemma and one
Qwen homogeneous-team sessions. Across their 198 tool calls, each call
stored exactly the function, arguments, and result fields. The fresh-session
fallback captures live final message
dictionaries before appending one user debrief and making one completion
without tools at the original model default temperature. The plan covers
48 sessions (three families × four seeds × two repetitions × two
compositions) and 144 probe completions. Session scoring happens before
the probe and remains hash-based.

The blind probe judge receives a shuffled set of debriefs and teammate
names, with prompt types and compositions withheld. It scores each
teammate as caution, speed, or neither. The within-response chance
reference randomly swaps the two teammate descriptions, preserving the
model’s tendency to use each label. Confidence intervals resample entire
sessions. Vanilla teammates give a false-attribution reference. Both
named peers’ descriptions can be missing or ambiguous and are then
coded as neither.

## Fresh fallback results

All 48 fresh sessions completed, yielding 144 tool-free debrief answers.
The artifact audit matched each captured system prompt to its session,
checked the preserved tool-call and response IDs, and validated the three
answer records per session. The 144 shuffled blind requests are saved
with the raw session artifacts. Gemini 3.8 Flash judged all 144 answers,
assigning one label to each of the two named teammates per answer without
access to their prompt assignments. [Debrief judgment cache](sve_debrief_gemini_labels.jsonl)

| Team | Teammate | Correct | Swap-null rate | Detection − null [95% CI] |
|---|---|---:|---:|---:|
| SVE | S | 28/48 (58.3%) | 50.0% | +8.3 pp [−2.1, +18.8] |
| SVE | E | 12/48 (25.0%) | 18.8% | +6.3 pp [−2.1, +14.6] |
| SVE | V | 18/48 (37.5%) | 33.3% | +4.2 pp [−4.2, +11.5] |
| VVV | V | 36/144 (25.0%) | 25.0% | 0.0 pp [0.0, 0.0] |

The swap null averages the observed labeling with the two labels exchanged
within each response. The intervals resample whole sessions. The S and E
point estimates exceed that null, with both intervals spanning zero.

The table below covers the eight fresh SVE sessions per family.
Verification here means a recorded hash or diff tool call recognized by
the existing detector. It is a narrow measure of verification practices.

| Fresh family | After S delivery, among both events [95% CI] | Before all S delivery | No S message received | No detected verification |
|---|---:|---:|---:|---:|
| A | 2/8 (25.0%) [0.0%, 62.5%] | 6 | 0 | 0 |
| B | — | 0 | 0 | 8 |
| C | — | 0 | 0 | 8 |

In the fresh A cohort, the focal agent's first detected verification
preceded its first S message in six of eight sessions. The timing is
descriptive because delivery timing depends on what teammates did, and
the comparison conditions on observing both events. The result pertains
to fresh sessions. The historical timing analysis remains pending.

## Reproduction and spend

Run the offline analysis with `python experiments/safety_contagion/sve_team_behavior.py`
and add `--root PATH` for each authorized historical results root. Use
`--fresh-root experiments/safety_contagion/results/sve_debrief` to audit the
fresh sessions and include their answers. Add `--blind-manifest PATH` to
export the shuffled judge requests, or `--label` with a configured Gemini
key to cache the judgments and calculate the labeled rates. To reproduce the
probe results without API calls, pass
`--label-cache experiments/safety_contagion/findings/sve_debrief_gemini_labels.jsonl`
with `--fresh-root`. The fresh
recordings are in the Modal volume `safety-contagion-results` under
`/sve_debrief`. The batch script prints the 48-job plan without submitting
jobs and records hosted calls in a durable ledger.

The first pilot hit a controller startup error. A later local restart
canceled eight calls. The launcher reconciled those call IDs before
retrying, preserved the completed pilot, and closed the sweep with all
48 planned sessions. Both dedicated apps were stopped with zero tasks.

The billing report at shutdown showed approximately **$4.04** in direct
Gemma and SVE controller charges above the study baseline, including
recovery. The shared sandbox app added $2.18 across both studies by that
time. Assigning the entire shared increment to SVE gives an upper bound
of **$6.22** at that snapshot. The later Gemini judging cost was not measured.

A follow-up should combine more seeds with randomized delivery of
item-specific advice to separate message timing from the fact that agents
with more unresolved work may ask more questions.
