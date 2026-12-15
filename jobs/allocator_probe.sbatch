#!/bin/bash
# Allocator acceptance: syntax, ownership gate, foreign-service rejection,
# concurrent O_EXCL claims, stale reclaim and own-token-only release.
#SBATCH --job-name=deskmcp-alloc-probe
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=2G
#SBATCH --time=00:15:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only).

source /project/aip-rahimk/slurm-deskmcp/jobs/env.sh
set +x
umask 077
R=$DESKMCP_ROOT
PIDS=()
status=0
cleanup(){
  for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
  python3 -I -B "$R/jobs/allocate.py" --run-root "$RUN_ROOT" --release || true
}
trap cleanup EXIT

# Fake token in the environment: if it shows up in the log, a dump leaked.
SENTINEL="ADESK_FAKE_TOKEN_7f3c91e0b4a"
export DESKMCP_FAKE_TOKEN="$SENTINEL"
LOG=/scratch/rahimk/slurm-deskmcp/logs/${SLURM_JOB_NAME}_${SLURM_JOB_ID}.out

echo "=== in-job syntax gate (no bytecode in project space) ==="
python3 -I -B -c 'import ast,sys; [ast.parse(open(f).read(), f) for f in sys.argv[1:]]' \
  "$R/jobs/allocate.py" "$R/jobs/allocator_probe.py" "$R/jobs/verify_claims.py" \
  "$R/mcp/readiness.py" "$R/evals/isolation_check.py" "$R/agent/provenance.py" || exit 1

echo "=== X lock + claim ownership ==="
Xvfb ":$DISP" -screen 0 1440x900x24 -nolisten tcp > "$RUN_ROOT/xvfb.log" 2>&1 &
DESKMCP_DISPLAY_PID=$!
export DESKMCP_DISPLAY_PID
PIDS+=("$DESKMCP_DISPLAY_PID")
for i in $(seq 1 10); do xdpyinfo -display ":$DISP" >/dev/null 2>&1 && break; sleep 1; done
python3 -I -B "$R/jobs/verify_claims.py" || exit 1

echo "=== loopback services with ownership echo ==="
(umask 077; head -c 24 /dev/urandom | base64 | tr -d '/+=' | head -c 16 > "$TMP/mcp.token")
export DESKMCP_MCP_TOKEN_FILE=$TMP/mcp.token
python3 -I "$R/mcp/server.py" --port "$MCP_PORT" --run-root "$RUN_ROOT" \
  --token-file "$DESKMCP_MCP_TOKEN_FILE" > "$RUN_ROOT/mcp.log" 2>&1 &
PIDS+=($!)
python3 -I "$R/evals/fixtures/server.py" --port "$DESKMCP_FIXTURE_PORT" \
  --run-dir "$RUN_ROOT" > "$RUN_ROOT/fixture.log" 2>&1 &
FIXTURE_PID=$!
PIDS+=("$FIXTURE_PID")
for i in $(seq 1 15); do
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$DESKMCP_FIXTURE_PORT/health" && \
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$MCP_PORT/health" && break
  sleep 1
done
python3 -I -B "$R/jobs/verify_claims.py" --health || exit 1

# A live foreign service on OUR claimed port must fail the ownership gate.
kill "$FIXTURE_PID" 2>/dev/null || true
DESKMCP_CLAIM_TOKEN=foreignlive python3 -I "$R/evals/fixtures/server.py" \
  --port "$DESKMCP_FIXTURE_PORT" --run-dir "$RUN_ROOT" >> "$RUN_ROOT/fixture.log" 2>&1 &
FOREIGN_PID=$!
PIDS+=("$FOREIGN_PID")
for i in $(seq 1 10); do
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$DESKMCP_FIXTURE_PORT/health" && break
  sleep 1
done
if python3 -I -B "$R/jobs/verify_claims.py" --health; then
  echo "FOREIGN_GATE=PASS (BAD: foreign service accepted)"; exit 1
else
  echo "FOREIGN_GATE=FAIL (correctly rejected)"
fi
kill "$FOREIGN_PID" 2>/dev/null || true
python3 -I "$R/evals/fixtures/server.py" --port "$DESKMCP_FIXTURE_PORT" \
  --run-dir "$RUN_ROOT" >> "$RUN_ROOT/fixture.log" 2>&1 &
PIDS+=($!)
for i in $(seq 1 10); do
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$DESKMCP_FIXTURE_PORT/health" && break
  sleep 1
done
python3 -I -B "$R/jobs/verify_claims.py" --health || exit 1

echo "=== concurrent claim allocator (isolated probe claim directory) ==="
PROBE_CLAIMS=/tmp/deskmcp_probe_claims_${SLURM_JOB_ID}
python3 -I -B "$R/jobs/allocator_probe.py" --run-root "$RUN_ROOT" \
  --claim-dir "$PROBE_CLAIMS" --workers 8 || status=1
rm -rf "$PROBE_CLAIMS"

echo "=== provenance + redaction self-test ==="
python3 -I "$R/agent/provenance.py" --run-root "$RUN_ROOT" \
  --task "allocator ownership and concurrency probe" || status=1
[ -f "$LOG" ] || { echo "REDACTION_SELF_TEST=LEAK"; status=1; }
if grep -q "$SENTINEL" "$LOG" 2>/dev/null || \
   grep -rq "$SENTINEL" "$RUN_ROOT" 2>/dev/null; then
  echo "REDACTION_SELF_TEST=LEAK"; status=1
else
  echo "REDACTION_SELF_TEST=CLEAN"
fi
echo "ALLOC_PROBE=done status=$status bundle=$RUN_ROOT"
exit "$status"
