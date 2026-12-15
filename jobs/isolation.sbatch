#!/bin/bash
# Array member of the concurrency acceptance: one allocated desktop footprint
# per task, held long enough to overlap. sbatch --array=0-15 jobs/isolation.sbatch
#SBATCH --job-name=deskmcp-isolation
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=12G
#SBATCH --time=00:30:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%A_%a.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%A_%a.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only).

source /project/aip-rahimk/slurm-deskmcp/jobs/env.sh
set +x
umask 077
R=$DESKMCP_ROOT
PIDS=()
cleanup(){
  for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
  python3 -I -B "$R/jobs/allocate.py" --run-root "$RUN_ROOT" --release || true
}
trap cleanup EXIT

Xvfb ":$DISP" -screen 0 1440x900x24 -nolisten tcp > "$RUN_ROOT/xvfb.log" 2>&1 &
DESKMCP_DISPLAY_PID=$!
export DESKMCP_DISPLAY_PID
PIDS+=("$DESKMCP_DISPLAY_PID")
for i in $(seq 1 10); do xdpyinfo -display ":$DISP" >/dev/null 2>&1 && break; sleep 1; done
python3 -I -B "$R/jobs/verify_claims.py" || exit 1

(umask 077; head -c 24 /dev/urandom | base64 | tr -d '/+=' | head -c 16 > "$TMP/mcp.token")
export DESKMCP_MCP_TOKEN_FILE=$TMP/mcp.token
python3 -I "$R/mcp/server.py" --port "$MCP_PORT" --run-root "$RUN_ROOT" \
  --token-file "$DESKMCP_MCP_TOKEN_FILE" > "$RUN_ROOT/mcp.log" 2>&1 &
PIDS+=($!)
python3 -I "$R/evals/fixtures/server.py" --port "$DESKMCP_FIXTURE_PORT" \
  --run-dir "$RUN_ROOT" > "$RUN_ROOT/fixture.log" 2>&1 &
PIDS+=($!)
for i in $(seq 1 15); do
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$DESKMCP_FIXTURE_PORT/health" && \
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$MCP_PORT/health" && break
  sleep 1
done
python3 -I -B "$R/jobs/verify_claims.py" --health || exit 1

# Non-secret marker: the aggregator's manifest join detects cross-job writes.
printf 'job=%s task=%s node=%s display=:%s tmp=%s run_root=%s\n' \
  "$SLURM_JOB_ID" "$SLURM_ARRAY_TASK_ID" "$SLURMD_NODENAME" "$DISP" \
  "$TMP" "$RUN_ROOT" > "$RUN_ROOT/isolation_marker.txt"
echo "[adesk] holding allocation to overlap with other array tasks"
sleep 45
expected="job=$SLURM_JOB_ID task=$SLURM_ARRAY_TASK_ID"
grep -q "$expected" "$RUN_ROOT/isolation_marker.txt" || {
  echo "ISOLATION_TASK=FAIL reason=marker_overwritten"; exit 1; }
python3 -I "$R/agent/provenance.py" --run-root "$RUN_ROOT" \
  --task "concurrency isolation array task $SLURM_ARRAY_TASK_ID" || exit 1
echo "ISOLATION_TASK=PASS job=$SLURM_JOB_ID task=$SLURM_ARRAY_TASK_ID display=:$DISP"
