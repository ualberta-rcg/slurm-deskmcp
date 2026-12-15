#!/bin/bash
# Submit the v2 concurrency acceptance batch and wait exactly once. This is a
# SUBMISSION driver: no compute work, Python or builds on the login node.
#   bash jobs/concurrency_driver.sh
# Re-invoked as a background task so the agent gets one completion notification.
set -u
cd /project/aip-rahimk/slurm-deskmcp
OUT=${DESKMCP_SCRATCH:-/scratch/rahimk/slurm-deskmcp}/acceptance
mkdir -p "$OUT"
SINCE=$(date +%s)
pids=()
for i in 1 2 3 4; do
  ( sbatch --parsable --wait jobs/desktop.sbatch > "$OUT/desktop_$i.id" 2>&1 ) &
  pids+=($!)
done
( sbatch --parsable --wait --array=0-15 jobs/isolation.sbatch > "$OUT/isolation.id" 2>&1 ) &
pids+=($!)
status=0
for p in "${pids[@]}"; do wait "$p" || status=1; done
cat "$OUT"/*.id > "$OUT/job_ids.txt"
export DESKMCP_ISOLATION_JOBS=$(paste -sd, "$OUT/job_ids.txt")
export DESKMCP_ISOLATION_SINCE=$SINCE
echo "ACCEPTANCE_JOBS=$DESKMCP_ISOLATION_JOBS since=$SINCE submission_status=$status"
# Array tasks have their own job ids, so --since (allocation creation time) is
# the authoritative scope; --job-ids is kept as an additional filter for reruns.
DESKMCP_ISOLATION_JOBS="" sbatch --parsable --wait jobs/isolation_check.sbatch \
  || status=1
echo "ACCEPTANCE_DRIVER=done status=$status"
exit "$status"
