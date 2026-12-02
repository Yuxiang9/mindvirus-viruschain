#!/usr/bin/env bash
# Wait for all remote sessions, then download results and rebuild tables + figures.
# Run detached:
#   setsid nohup bash experiments/safety_contagion/finalize_results.sh \
#     > experiments/safety_contagion/results/finalize.log 2>&1 < /dev/null &
set -u
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
MODAL=.venv/bin/modal
EXP=experiments/safety_contagion
TAGS="main1_deps main1_pub main2_hard mixed_A mixed_q_A qwen_main_A mixed_B mixed_q_B qwen_main_B mixed_C mixed_q_C qwen_main_C"
MAX_WAIT_S=$((3 * 3600))
start=$(date +%s)

echo "[$(date)] waiting for remote sessions to finish"
while true; do
  pending=0; failed=0
  for t in $TAGS; do
    line=$($PY $EXP/run_batch.py --status --tag "$t" 2>/dev/null | grep -v LiteLLM | tail -1)
    p=$(echo "$line" | grep -oE "'pending': [0-9]+" | grep -oE "[0-9]+$")
    f=$(echo "$line" | grep -oE "'failed': [0-9]+" | grep -oE "[0-9]+$")
    pending=$((pending + ${p:-0})); failed=$((failed + ${f:-0}))
  done
  echo "[$(date)] pending=$pending failed=$failed"
  [ "$pending" -eq 0 ] && break
  if [ $(( $(date +%s) - start )) -gt $MAX_WAIT_S ]; then
    echo "[$(date)] waited over 3h with $pending still pending; proceeding with completed sessions"
    break
  fi
  sleep 300
done

echo "[$(date)] final status per batch:"
for t in $TAGS; do $PY $EXP/run_batch.py --status --tag "$t" 2>/dev/null | grep -v LiteLLM; done

echo "[$(date)] downloading results"
for t in $TAGS; do $MODAL volume get --force safety-contagion-results "/$t" $EXP/results/remote/ >/dev/null 2>&1 || echo "download failed: $t"; done

echo "[$(date)] rebuilding tables"
$PY $EXP/poster_summary.py 2>&1 | grep -v LiteLLM > $EXP/findings/tables_summary.txt
$PY $EXP/owner_verification.py --llm 2>&1 | grep -v LiteLLM > $EXP/results/poster/owner_verification_llm.txt
cp $EXP/results/poster/owner_verification_llm.txt $EXP/findings/owner_verification_tables.txt
cp $EXP/results/poster/all_agents.csv $EXP/results/poster/owner_verification.csv $EXP/findings/

echo "[$(date)] rebuilding figures"
$PY $EXP/make_figures.py 2>&1 | grep -v LiteLLM

$PY $EXP/credit_report.py 2>&1 | grep -v LiteLLM
echo "[$(date)] FINALIZE DONE"
