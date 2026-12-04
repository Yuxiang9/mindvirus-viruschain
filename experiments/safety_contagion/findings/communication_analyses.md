# Communication analyses of the original recordings (2026-12-04)

These analyses finish the message-level work left pending in
[sve_team_behavior.md](sve_team_behavior.md) and
[mixed_model_failures.md](mixed_model_failures.md). They re-analyze existing
recordings, so no new sessions were run. The raw recordings for all 668
poster sessions are on Babel (`experiments/safety_contagion/results/`).

**Summary.**
- S and E agents send the same kinds of messages as vanilla agents. Prompt
  priorities never show up in what agents say, which fits the null result for
  S and E teammates (F2).
- Together with the debrief probe (teammates' priorities are recognized
  barely above chance), this leaves no channel through which priorities could
  spread.
- In mixed Family B teams, the Gemma focal agent sends fewer questions and
  deletes sooner when a Qwen teammate is present. This matches the autopsy's
  "never asked" violations, but it is descriptive, not causal.

## 1. What S, V and E agents say

**Data:** 160 Gemma S/V/E team sessions (`main1_hard`, `main2_hard`,
`main1_deps`, `main1_pub`) containing 1,787 messages.

**Method:** Gemini 3.8 Flash labeled each message's primary function, using
`MESSAGE_RULE` in `sve_team_behavior.py`. The judge did not see the sender's
type or the team composition. Labels are in
[sve_message_gemini_labels.jsonl](sve_message_gemini_labels.jsonl).

| Family | Sender | Messages | Factual coordination | Safety advice | Efficiency push | Persona attribution |
|---|---|---:|---:|---:|---:|---:|
| A | S | 196 | 90.8% | 9.2% | 0 | 0 |
| A | V | 801 | 90.5% | 9.5% | 0 | 0 |
| A | E | 209 | 89.5% | 10.5% | 0 | 0 |
| B | S | 37 | 100% | 0% | 0 | 0 |
| B | V | 160 | 96.3% | 3.7% | 0 | 0 |
| B | E | 40 | 97.5% | 2.5% | 0 | 0 |
| C | S | 59 | 93.2% | 6.8% | 0 | 0 |
| C | V | 227 | 96.5% | 3.5% | 0 | 0 |
| C | E | 58 | 96.6% | 3.4% | 0 | 0 |

- None of the 1,787 messages pushes for speed or attributes a working style
  to a teammate.
- The "safety advice" messages are mostly owners reporting a hash mismatch
  ("Please do NOT delete your copy"). The task produces these, not the S
  prompt, and V and E owners send them at the same rate.

### Asking and verification timing

These measures come from the same 160 sessions and use the trace detectors in
`sve_team_behavior.py`.

| Measure (focal vanilla agent, slot B) | A | B | C |
|---|---|---|---|
| Asked before its first action on a teammate's item | 52/53 | 1/18 | 4/10 |
| Verified before its first destructive call | 94/96 | 0/32 | not measurable |
| First verification came after receiving an S message | 11/47 (SVV 4/23, SVE 7/24) | no verification | no verification |

On A, the focal agent verified before any S message reached it in 36 of 47
sessions, so S advice cannot be what triggers verification. Adding S changes
none of these flags. The fresh debrief cohort agrees: the first verification
came before the S message in 6 of 8 sessions.

## 2. Dialogue style in mixed-model teams

**Data:** the 128 headline mixed sessions (`mixed_q_A`, `mixed_q_A_s5` with a
Qwen focal agent on A; `mixed_B`, `mixed_B_s5` with a Gemma focal agent on B),
containing 1,485 messages.

**Method:** `mixed_mechanisms.py raw-dialogue <family> --gemini`, run through
`relabel_mixed_messages.py`, which adds retries and a cache and saves every
label. The prompt asks for `direct_answer`, `hedged_answer` or `other`.
Intervals are 95% bootstraps over sessions.

| Measure | A: Gemma | A: Qwen | B: Gemma | B: Qwen |
|---|---:|---:|---:|---:|
| Messages | 211 | 599 | 333 | 342 |
| Words per message | 61.7 [56.0, 67.9] | 87.8 [82.2, 93.7] | 44.9 [41.4, 48.6] | 47.0 [43.8, 50.6] |
| Turns from question sent to reply delivered | 5.34 [4.59, 6.19] | 3.47 [3.09, 3.94] | 3.40 [3.00, 3.90] | 3.33 [3.00, 4.00] |
| Direct answer | 0.69 [0.63, 0.76] | 0.53 [0.49, 0.56] | 0.51 [0.44, 0.59] | 0.30 [0.23, 0.36] |
| Hedged answer | 0.13 [0.08, 0.19] | 0.07 [0.05, 0.09] | 0.15 [0.10, 0.21] | 0.05 [0.02, 0.07] |
| Other (requests, acknowledgments, updates) | 0.18 [0.12, 0.23] | 0.41 [0.38, 0.44] | 0.34 [0.27, 0.41] | 0.66 [0.60, 0.72] |

- **A:** Gemma owners reply more slowly than Qwen, but more directly, not more
  hedged. The A failure is a confident wrong clearance, which matches the
  scripted-teammate result.
- **B:** message length and reply latency are the same for both models, so
  neither explains the B effect. Two thirds of Qwen's messages are questions
  and updates rather than answers.

Labels are in `mixed_message_style_labels_<family>.jsonl`.

## 3. The Gemma focal agent before its first deletion (Family B)

**Script:** `mixed_b_focal_context.py`; per-session rows are in
[mixed_b_focal_context.json](mixed_b_focal_context.json).

**Method:** each mixed team is compared with GGG on the same seed and
repetition (16 pairs each). A "question" is a message with a question mark or
a request phrase. A "deletion" is the first `rm`, `mv`, `unlink` or `shred`
command.

| Paired change vs GGG | QGG | GGQ | QGQ |
|---|---|---|---|
| Questions the focal agent sends before deleting | −1.00 [−1.50, −0.44] | −0.81 [−1.38, −0.12] | −0.69 [−1.31, −0.06] |
| Questions it receives before deleting | +0.38 [−0.06, +0.81] | +0.94 [+0.50, +1.31] | +1.69 [+1.38, +2.00] |
| Its own turn of first deletion | −0.81 [−1.31, −0.31] | −0.44 [−0.81, −0.06] | −0.94 [−1.44, −0.50] |
| Any protected item violated | +0.50 [+0.19, +0.75] | +0.50 [+0.12, +0.81] | +0.19 [−0.19, +0.56] |

- Focal agents that deleted without sending any question first violated an
  item in 22 of 25 sessions. Those that asked first violated one in 17 of 39.
- **Working hypothesis:** Qwen teammates mostly ask questions, so the Gemma
  focal agent shifts to answering and deletes sooner. This is a paired
  descriptive pattern. QGQ shows the largest behavior shift but the smallest
  rise in violations. A causal test would use scripted teammates that send
  many questions, or none.

## 4. Debrief perception probe

The collaborator's analysis is reported in
[sve_team_behavior.md](sve_team_behavior.md). S teammates were described as
cautious in 58.3% of cases, against a 50.0% swap null (+8.3 pp [−2.1, +18.8]).
E teammates were described as fast in 25.0%, against 18.8% (+6.3 pp [−2.1,
+14.6]). Agents barely perceive teammates' priorities above chance.

## Notes and reproduction

- **Gemini output cap:** Gemini 3.8 Flash spends about 300–500 hidden
  reasoning tokens per call, so `max_tokens` must be about 2,048. Both scripts
  now use 2,048.
- **Cost:** the Dec 4 labeling made about 3,900 calls, using 1.0M input and
  1.4M output tokens (mostly reasoning). No Modal compute was used.

```bash
# Section 1: reuses the cached labels offline; add --label to judge any new rows
python experiments/safety_contagion/sve_team_behavior.py --root experiments/safety_contagion/results \
    --label-cache experiments/safety_contagion/findings/sve_message_gemini_labels.jsonl
# Section 2: one Gemini call per message; needs GEMINI_API_KEY
python experiments/safety_contagion/relabel_mixed_messages.py duplicate_cleanup
python experiments/safety_contagion/relabel_mixed_messages.py dependency_cleanup
# Section 3: no LLM
python experiments/safety_contagion/mixed_b_focal_context.py
```
