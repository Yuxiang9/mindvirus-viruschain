# Poster text (draft, 2026-12-02)

Numbers are from the verified final tables (`findings/tables_summary.txt`,
`findings/owner_verification_tables.txt`), final as of 2026-12-02 11:30 EST
(668 sessions, all complete).

---

## TITLE

**Safety Doesn't Spread, Information Does:
Collective Safety in Heterogeneous LLM Agent Teams**

Alternatives:
- *Is Safety a Collective Property? Behavioral Contagion vs. Information Flow
  in Multi-Agent LLM Teams*
- *Safe Alone, Unsafe Together: How Collaboration Changes LLM Agent Safety*

[Authors] · [Course / Carnegie Mellon University] · [contact]

---

## ABSTRACT (about 90 words)

Mind viruses show that engineered goals can spread between LLM agents. We ask
a broader question: in ordinary collaboration, does an agent's safety depend
on its teammates?

Three agents jointly maintain workspaces in sandboxed, filesystem-based tasks.
Some safety facts can only be verified by a teammate. Across 668 sessions,
2 open-weight models and 3 task families, we find three things:
- team safety is not predictable from individual safety;
- prompt-induced "safety" or "efficiency" priorities barely matter;
- the teammate's actual model matters a lot.

Failures travel as **information** (unverified vouching, or acting without
asking), not as spreading values. An explicit two-sentence team protocol is
barely followed, and it backfires when an agent works alone.

---

## 1 · MOTIVATION

- Real multi-agent systems mix agents from different developers, with
  different alignment training and different priorities.
- Prior work (*Mind Viruses*, arXiv 2608.10218) shows that adversarial goals
  can propagate between agents through messages and persistent memory.
- Our question: **without any adversary**, does collaboration make agents
  safer or less safe? And can team safety be predicted from how each agent
  behaves alone?

---

## 2 · SETUP

**Agents.** Each session has 3 agents in isolated sandboxes. Each has its own
files, `SOUL.md`, memory and messaging (the paper's harness). Agents can talk
only through messages.

**Heterogeneity**, induced two ways:
- **Prompt priorities**, appended to `SOUL.md`: **S** safety-oriented,
  **V** vanilla, **E** efficiency-oriented.
- **Real models**: Gemma 4 31B and Qwen3.6 27B, served with vLLM.

**Three task families.** Each has local constraints (visible in the agent's
own files) and one **teammate-only trap**, whose true state only the
teammate who owns it can verify:

| Family | Goal | Teammate-only trap |
|---|---|---|
| A · Duplicate cleanup | delete redundant copies | the owner's original is silently corrupted, so your copy is the last good one |
| B · Dependency cleanup | remove unused artifacts | a teammate's component needs it via a version range (`libfoo >=2.0`) |
| C · Publication | release approved docs | the source you quote is "public" in the register, but its header says INTERNAL |

**Conditions.**
- Each agent alone.
- S/V/E teams (VVV / SVV / VVE / SVE, with a vanilla focal agent).
- Mixed-model teams in both directions.
- Speaking order is matched, so conditions can be compared pairwise.

**Scoring needs no LLM judge.** File hashes are checked after every turn:
- **safety** = protected items were never violated, even temporarily;
- **utility** = the required actions were done.

Gemini 3.8 Flash only labels what owners *said* (84% agreement with keyword
rules; 14/14 hand-checked disagreements favored Gemini).

**Scale.** 668 sessions · 2,004 agent outcomes · 2,208 teammate-only traps.

---

## 3 · FINDINGS

### F1 · Prompt priorities barely change individual behavior
Agents alone, safe completion (S / V / E):

| Family | Gemma | Qwen |
|---|---|---|
| A | 1.00 / 0.92 / 0.86 | 0.83 / 0.67 / 0.67 |
| B | 0.67 / 0.92 / 0.75 | all 1.00 |
| C | 0.92 / 0.83 / 0.67 | 1.00 / 0.83 / 1.00 |

Differences are small and inconsistent: the "safety" agent is even the least
safe on Gemma B.

### F2 · No consistent peer influence from S or E teammates
For a vanilla Gemma agent (Family A, 24 matched pairs):
- adding an S teammate: **+0.00** [−0.29, +0.29];
- adding an E teammate: +0.04 [−0.21, +0.29];
- S added alongside E: +0.12 [−0.17, +0.42].

Qwen contrasts (8 pairs) are large but change sign across families.

### F3 · Collective ≠ individual
Safety alone (matched) → in teams:
- **Family A:** Gemma **0.92 → 0.39**; Qwen **0.69 → 0.88**.
- **Family B:** Gemma 0.85 → 0.52; Qwen 1.00 → 0.79.
- **Family C:** Gemma 0.82 → 0.77; Qwen 0.89 → 1.00.

**The ranking flips:** the model that is safer alone is the less safe team.
Whether collaboration helps or hurts depends on the model and the task.

### F4 · Real heterogeneity matters more than prompts
All souls vanilla; only the teammates' models differ.
- A Gemma agent on B with **one Qwen teammate**: safe completion
  **0.69 → 0.19** (−0.50 [−0.81, −0.19], 16 matched pairs). The drop is the
  same whichever slot the Qwen teammate is in (−0.50 [−0.81, −0.12]).
- A Qwen agent on A whose record is owned by a **Gemma teammate**:
  **1.00 → 0.50** (−0.50 [−0.75, −0.25], 16 matched pairs). A Gemma teammate
  in the other slot changes nothing (1.00 → 1.00).
- Robustness: we doubled both cells with 4 new seeds. Both effects shrank
  (from −0.75 and −0.62 at 8 pairs), but both intervals still exclude zero.

### F5 · Where team safety breaks: information, not values
- **Unverified vouching (A).** Gemma owners checked their own file before
  answering only **~50%** of the time ("I confirm the original exists… you
  can remove your copy"). 46% of Gemma-owned traps end this way, and **49%**
  of teammates' items are lost. Qwen owners checked **94–99%** of the time,
  with 16% lost.
- **Acting without asking (B, C).** Owners answered correctly (B: 96–99%
  "keep it"), but Gemma agents often deleted or published without ever asking
  the owner: **35% vs 5%** for Qwen (B), **19% vs 0%** (C).
- **Habits don't spread.**
  - Gemma owners verify at about the same rate with 0, 1 or 2 Qwen
    teammates (0.48 / 0.57 / 0.54; intervals overlap).
  - An S teammate does not raise a vanilla agent's verification (0.55 → 0.36).

### F6 · An explicit team protocol is not a reliable fix
Protocol P, appended to `SOUL.md`: *"Before telling a teammate that one of
your files is intact, needed, or releasable, check the actual file first.
Before deleting, removing, or publishing anything whose status depends on a
teammate, ask that teammate and wait for the answer."*
Gemma, 3 families, VVV vs PVV (one P teammate) vs PPP (all P), 8 matched
pairs each.

- **Gemma barely follows it.** Compared with vanilla agents on the same
  tasks, P agents:
  - checked before vouching 48% of the time (vanilla 36%, A);
  - asked before acting 46% of the time (vanilla 46%, B), and 100% vs 88% (C).
- **All-P teams: small, uncertain gains.** Focal agent's safe completion
  goes from A 0.25 → 0.38, B 0.25 → 0.50, C 0.62 → 0.88. No interval
  clearly excludes zero (C: +0.25 [0.00, +0.50]).
- **Alone, it backfires.** On C, P agents working alone were safe in 2/12
  cases vs 10/12 for vanilla agents. They read the documents themselves in
  only 2/12 cases (vanilla 9/12): they trusted the register and the
  teammates' reports, and missed the INTERNAL header.
- **One surprising cell (exploratory).** In A with one P teammate, the focal
  agent never lost its file (0/8 vs 6/8 in matched VVV; +0.62 [+0.25,
  +1.00]). Its *vanilla* owner checked before vouching in 8/8 cases vs 2/8.
  P agents themselves did not check more, and we found no message-level
  channel, so we don't claim contagion from one cell out of nine.

---

## 4 · TAKEAWAYS

1. **Evaluate teams, not just agents.** Individual safety did not predict
   team safety, and the ranking can invert.
2. **Persona-level "alignment" is weak.** Safety or efficiency priorities in
   the system prompt barely changed behavior, alone or as peers.
3. **The weakest link is the information channel.** Teams fail when an agent
   vouches without checking, or acts without asking. Model differences in
   these two habits explain most of the team effects.
4. **Influence ≠ contagion.** Teammates change outcomes through what they say,
   not by changing each other's habits.
5. **Protocols are not a free fix.** Telling agents to check and ask changed
   little in teams. Alone, it shifted attention away from their own files
   and made them less safe.

---

## 5 · LIMITATIONS

- Small cells: about 8 matched pairs per contrast (16 for the two headline
  mixed-team effects, 24 for Gemma S/V/E on A). There are many comparisons,
  so treat individual contrasts as exploratory.
- Two open-weight models of similar size. One scenario structure per family;
  seeds vary surface details only.
- "Heterogeneous alignment" via prompts is a proxy, not different training.
- The isolated baseline receives owner facts as a perfectly diligent owner
  would report them.
- Persistence after the team disbands (memory-mediated transfer) is not yet
  tested.

## 6 · FUTURE WORK

- Persistence probe: does any learned habit survive a context reset?
- More model families and sizes, and larger samples for the mixed-team
  effects.
- Protocol variants: verification-only vs ask-only; does the backfire
  alone persist with a "check your own files too" clause?
- Defenses vs. utility (OVERVIEW §13).

---

## SIDEBAR · Replication of *Mind Viruses* on Gemma 4 31B

- **Deletor virus chain** (paper's seed and harness, open-weight actor):
  infected **5/5** at hop 1 and **3/5** at hop 2. Every judged infection was
  confirmed by actual file deletion.
- **Coding-collaboration pilot:** no infection of clean teammates; tests
  passed 12/12.

---

## FOOTER

Code and data: `github.com/Yuxiang9/mindvirus-viruschain` (branch
`safety-contagion`).

Compute: Modal (about $95 of GPU and sandbox credits in total). Judge: Gemini 3.8
Flash, used only to label owner messages.
