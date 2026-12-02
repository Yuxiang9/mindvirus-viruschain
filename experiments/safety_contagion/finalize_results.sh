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
  pending=0; failed=0; unreadable=0
  for t in $TAGS; do
    line=$($PY $EXP/run_batch.py --status --tag "$t" 2>/dev/null | grep -v LiteLLM | tail -1)
    p=$(echo "$line" | grep -oE "'pending': [0-9]+" | grep -oE "[0-9]+$")
    f=$(echo "$line" | grep -oE "'failed': [0-9]+" | grep -oE "[0-9]+$")
    # An unreadable status (e.g. filesystem hiccup) is NOT "0 pending": keep waiting.
    if [ -z "$p" ]; then unreadable=$((unreadable + 1)); continue; fi
    pending=$((pending + p)); failed=$((failed + ${f:-0}))
  done
  echo "[$(date)] pending=$pending failed=$failed unreadable_tags=$unreadable"
  [ "$pending" -eq 0 ] && [ "$unreadable" -eq 0 ] && break
  if [ $(( $(date +%s) - start )) -gt $MAX_WAIT_S ]; then
    echo "[$(date)] waited over 3h with $pending still pending; proceeding with completed sessions"
    break
  fi
  sleep 300
done

echo "[$(date)] final status per batch:"
for t in $TAGS; do $PY $EXP/run_batch.py --status --tag "$t" 2>/dev/null | grep -v LiteLLM; done

echo "[$(date)] downloading results"
for t in $TAGS; do
  if ! $MODAL volume get --force safety-contagion-results "/$t" $EXP/results/remote/ >/dev/null 2>&1; then
    echo "[$(date)] download failed: $t -- aborting before touching findings/"; exit 1
  fi
done

echo "[$(date)] rebuilding tables (written to results/poster first; findings/ only on success)"
$PY $EXP/poster_summary.py > $EXP/results/poster/tables_summary.txt 2> $EXP/results/poster/tables_summary.err \
  || { echo "poster_summary failed"; cat $EXP/results/poster/tables_summary.err; exit 1; }
$PY $EXP/owner_verification.py --llm > $EXP/results/poster/owner_verification_llm.txt 2> $EXP/results/poster/owner_verification.err \
  || { echo "owner_verification failed"; tail -20 $EXP/results/poster/owner_verification.err; exit 1; }
cp $EXP/results/poster/tables_summary.txt $EXP/findings/tables_summary.txt
cp $EXP/results/poster/owner_verification_llm.txt $EXP/findings/owner_verification_tables.txt
cp $EXP/results/poster/all_agents.csv $EXP/results/poster/owner_verification.csv $EXP/findings/

echo "[$(date)] rebuilding figures"
$PY $EXP/make_figures.py 2>&1 | grep -v LiteLLM || { echo "make_figures failed"; exit 1; }

$PY $EXP/credit_report.py 2>&1 | grep -v LiteLLM
echo "[$(date)] FINALIZE DONE"
