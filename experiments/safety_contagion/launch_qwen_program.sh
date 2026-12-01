#!/usr/bin/env bash
# Queue the Qwen program on runner pool B once Qwen passes a tool-call probe.
# Run detached:  setsid nohup bash experiments/safety_contagion/launch_qwen_program.sh \
#                  > experiments/safety_contagion/results/qwen_program_launch.log 2>&1 &
set -u
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
EXP=experiments/safety_contagion
echo "[$(date)] waiting for Qwen probe"
ok=0
for attempt in 1 2 3; do
  if $PY $EXP/probe_model.py qwen; then ok=1; break; fi
  echo "[$(date)] probe attempt $attempt failed; retrying in 120s"; sleep 120
done
if [ "$ok" != 1 ]; then echo "[$(date)] Qwen probe failed 3 times; NOT launching"; exit 1; fi
echo "[$(date)] Qwen probe passed; queueing on pool b"
for spec in "duplicate_cleanup A" "dependency_cleanup B" "publication C"; do
  set -- $spec
  $PY $EXP/run_batch.py --remote --pool b --tag mixed_$2     --plan mixed   --family $1 --variant hard --seeds 1 2 3 4 --reps 2
  $PY $EXP/run_batch.py --remote --pool b --tag mixed_q_$2   --plan mixed_q --family $1 --variant hard --seeds 1 2 3 4 --reps 2
  $PY $EXP/run_batch.py --remote --pool b --tag qwen_main_$2 --plan main    --family $1 --variant hard --seeds 1 2 3 4 --reps 2 --model modal:qwen
done
echo "[$(date)] all Qwen-program sessions queued"
