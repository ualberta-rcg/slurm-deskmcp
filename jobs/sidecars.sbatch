#!/bin/bash
# Hybrid adoption: stage pinned clones into node-local $SLURM_TMPDIR, attempt
# checksum-verified/Node sidecars with bounded timeouts, then prove the stdlib
# ctypes XTEST/CDP/AT-SPI fallback (mcp/sidecars.md). Expected: npm 000 is a
# LOGGED failure, never a relaxed gate. No clone is modified in place.
#   sbatch jobs/sidecars.sbatch
#SBATCH --job-name=deskmcp-sidecars
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=8G
#SBATCH --time=00:45:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only).

source /project/aip-rahimk/slurm-deskmcp/jobs/env.sh
set +x
umask 077
R=$DESKMCP_ROOT
PIDS=()
status=0
sidecars=0
cleanup(){
  for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
  python3 -I -B "$R/jobs/allocate.py" --run-root "$RUN_ROOT" --release || true
}
trap cleanup EXIT

SENTINEL="ADESK_FAKE_TOKEN_7f3c91e0b4a"
export DESKMCP_FAKE_TOKEN="$SENTINEL"
LOG=/scratch/rahimk/slurm-deskmcp/logs/${SLURM_JOB_NAME}_${SLURM_JOB_ID}.out

echo "=== module versions (module spider before load) ==="
module --force purge >/dev/null 2>&1 || true
module spider StdEnv/2026 python/3.14.7 nodejs/24.22.3 \
  > "$RUN_ROOT/module_spider.log" 2>&1 || true
module load StdEnv/2026 python/3.14.7 nodejs/24.22.3 >/dev/null 2>&1 || {
  echo "SIDECAR_DOCTOR modules=unavailable"; exit 1; }
echo "SIDECAR_DOCTOR modules=ok node=$(node --version 2>&1) python=$(python3 --version 2>&1)"

echo "=== stage pinned clones node-locally (never modify in place) ==="
STAGE=$SLURM_TMPDIR/deskmcp_clones_$DESKMCP_ALLOC_ID
mkdir -p "$STAGE" "$TMP/npm-cache"
for c in computer-use-linux playwright-mcp mcp-vnc; do
  mkdir -p "$STAGE/$c"
  cp -a "$R/third_party/$c/." "$STAGE/$c/" || status=1
  echo "SIDECAR_STAGED $c head=$(git -C "$STAGE/$c" rev-parse --short HEAD 2>/dev/null || echo pinned)"
done
export npm_config_cache="$TMP/npm-cache"
export npm_config_update_notifier=false
export npm_config_fetch_timeout=20000
export npm_config_fetch_retries=0

echo "=== status-only egress (no large downloads) ==="
GITHUB_CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 8 https://github.com || true)
echo "SIDECAR_REACH github=${GITHUB_CODE:-000}"

echo "=== computer-use-linux: checksummed release only ==="
RELEASE=$R/third_party/releases/computer-use-linux
if [ -f "$RELEASE/SHA256SUMS" ] && [ -x "$RELEASE/mcp" ] && \
   (cd "$RELEASE" && sha256sum -c SHA256SUMS > "$RUN_ROOT/cu_sha.log" 2>&1); then
  cp "$RELEASE/mcp" "$STAGE/computer-use-linux/mcp"
  (umask 077; head -c 24 /dev/urandom | base64 | tr -d '/+=' | head -c 16 \
     > "$TMP/cu_mcp.token")
  COMPUTER_USE_LINUX_ENABLE_SHELL=0 \
  COMPUTER_USE_LINUX_MCP_TOKEN_FILE="$TMP/cu_mcp.token" \
    timeout 20 "$STAGE/computer-use-linux/mcp" doctor \
    > "$RUN_ROOT/cu_doctor.json" 2> "$RUN_ROOT/cu_doctor.err" || true
  if grep -q '"readiness"' "$RUN_ROOT/cu_doctor.json" 2>/dev/null; then
    echo "SIDECAR_DOCTOR computer-use-linux=ready doctor=$RUN_ROOT/cu_doctor.json"
    sidecars=$((sidecars+1))
  else
    echo "SIDECAR_DOCTOR computer-use-linux=unavailable reason=doctor_failed"
  fi
else
  echo "SIDECAR_DOCTOR computer-use-linux=unavailable reason=no_checksummed_release"
fi

echo "=== playwright-mcp / mcp-vnc: bounded npm staging ==="
for c in playwright-mcp mcp-vnc; do
  if (cd "$STAGE/$c" && timeout 120 npm ci --no-audit --no-fund \
      > "$RUN_ROOT/${c}_npm.log" 2>&1); then
    if [ -f "$STAGE/$c/dist/index.js" ]; then
      echo "SIDECAR_DOCTOR $c=source_built dist=$STAGE/$c/dist/index.js"
      sidecars=$((sidecars+1))
    else
      echo "SIDECAR_DOCTOR $c=npm_ok_no_dist"
    fi
  else
    echo "SIDECAR_DOCTOR $c=unavailable reason=npm_ci_failed log=$RUN_ROOT/${c}_npm.log"
  fi
done

echo "=== authoritative stdlib fallback (no sidecar dependency) ==="
Xvfb ":$DISP" -screen 0 1440x900x24 -nolisten tcp > "$RUN_ROOT/xvfb.log" 2>&1 &
DESKMCP_DISPLAY_PID=$!
export DESKMCP_DISPLAY_PID
PIDS+=("$DESKMCP_DISPLAY_PID")
for i in $(seq 1 10); do xdpyinfo -display ":$DISP" >/dev/null 2>&1 && break; sleep 1; done
(umask 077; head -c 24 /dev/urandom | base64 | tr -d '/+=' | head -c 16 > "$TMP/mcp.token")
export DESKMCP_MCP_TOKEN_FILE=$TMP/mcp.token
python3 -I "$R/mcp/server.py" --port "$MCP_PORT" --run-root "$RUN_ROOT" \
  --token-file "$DESKMCP_MCP_TOKEN_FILE" > "$RUN_ROOT/mcp.log" 2>&1 &
PIDS+=($!)
python3 -I -B "$R/mcp/unix_server.py" --run-root "$RUN_ROOT" \
  > "$RUN_ROOT/unix_server.log" 2>&1 &
PIDS+=($!)
for i in $(seq 1 15); do
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$MCP_PORT/health" && \
  grep -q unix_listening "$RUN_ROOT/unix_server.log" && break
  sleep 1
done
python3 -I -B "$R/jobs/verify_claims.py" || status=1
python3 -I -B "$R/mcp/capabilities.py" --run-root "$RUN_ROOT" --doctor || status=1
python3 -I -B "$R/mcp/control_test.py" --url "http://127.0.0.1:$MCP_PORT/mcp" \
  --token-file "$DESKMCP_MCP_TOKEN_FILE" --run-root "$RUN_ROOT" || status=1
python3 -I -B "$R/mcp/peer_client.py" --run-root "$RUN_ROOT" || status=1

echo "=== provenance + redaction self-test ==="
python3 -I "$R/agent/provenance.py" --run-root "$RUN_ROOT" \
  --task "staged sidecars + stdlib control fallback" || status=1
[ -f "$LOG" ] || { echo "REDACTION_SELF_TEST=LEAK"; status=1; }
if grep -q "$SENTINEL" "$LOG" 2>/dev/null || \
   grep -rq "$SENTINEL" "$RUN_ROOT" 2>/dev/null; then
  echo "REDACTION_SELF_TEST=LEAK"; status=1
else
  echo "REDACTION_SELF_TEST=CLEAN"
fi
echo "SIDECAR_RESULT staged=3 ready=$sidecars fallback=tested status=$status bundle=$RUN_ROOT"
exit "$status"
