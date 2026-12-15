#!/bin/bash
# Step 5 zero-change prototype: Xvnc + pinned mcp-vnc stdio + tiny MCP client.
# Proves an RFB tool path with no /var/www, /etc, or system-template changes.
#   sbatch jobs/vnc_proto.sbatch
#SBATCH --job-name=deskmcp-vnc-proto
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=8G
#SBATCH --time=00:30:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only).

set +x
umask 077
source /project/aip-rahimk/slurm-deskmcp/jobs/env.sh
R=/project/aip-rahimk/slurm-deskmcp
DESKMCP_PIDS=()
FINALIZED=0
cleanup(){
  [ "$FINALIZED" = 1 ] && return
  FINALIZED=1
  for pid in "${DESKMCP_PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
  sleep 1
  for pid in "${DESKMCP_PIDS[@]}"; do kill -9 "$pid" 2>/dev/null || true; done
  python3 -I -B "$R/jobs/allocate.py" --run-root "$RUN_ROOT" --release || true
  python3 -I "$R/agent/provenance.py" --run-root "$RUN_ROOT" \
    --task "mcp-vnc RFB prototype" || echo "[adesk] provenance reported a concern"
  echo "[adesk] bundle=$RUN_ROOT"
}
trap cleanup EXIT

module --force purge >/dev/null 2>&1 || true
module load StdEnv/2026 >/dev/null 2>&1
module load python/3.14.7 >/dev/null 2>&1
module load nodejs/24.22.3 >/dev/null 2>&1
echo "[adesk] node=$(node --version 2>&1) python=$(python3 --version 2>&1) vncpasswd=$(command -v vncpasswd || echo absent)"

# npm install/build is a compute-node job step, never a login-node action.
mkdir -p "$TMP/mcp-vnc" "$TMP/npm-cache"
cp -a "$R/third_party/mcp-vnc/." "$TMP/mcp-vnc/"
export npm_config_cache="$TMP/npm-cache"
export npm_config_update_notifier=false
if ! (cd "$TMP/mcp-vnc" && npm ci --no-audit --no-fund > "$RUN_ROOT/npm.log" 2>&1); then
  echo "[adesk] NPM_INSTALL=FAILED (see $RUN_ROOT/npm.log); no registry access?"
  exit 1
fi
if ! (cd "$TMP/mcp-vnc" && npm run build >> "$RUN_ROOT/npm.log" 2>&1); then
  echo "[adesk] NPM_BUILD=FAILED (see $RUN_ROOT/npm.log)"
  exit 1
fi
echo "[adesk] npm=ok dist=$(test -f "$TMP/mcp-vnc/dist/index.js" && echo yes || echo no)"

# Xvnc replaces Xvfb on this display; VNC_PASSWORD is exported to children only.
export DESKMCP_ENABLE_VNC=1
# All ports are allocator-claimed; no SLOT modulo derivations.
: "${VNC_PORT:?jobs/allocate.py must set VNC_PORT}"
: "${DESKMCP_FIXTURE_PORT:?jobs/allocate.py must set DESKMCP_FIXTURE_PORT}"
source "$R/desktop/launchers.sh"
python3 -I -B "$R/jobs/verify_claims.py" || exit 1
deskmcp_start_display || exit 1
deskmcp_start_xfce || exit 1
python3 -I "$R/evals/fixtures/server.py" --port "$DESKMCP_FIXTURE_PORT" \
  --run-dir "$RUN_ROOT" > "$RUN_ROOT/fixture.log" 2>&1 &
DESKMCP_PIDS+=($!)
for i in $(seq 1 10); do
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$DESKMCP_FIXTURE_PORT/health" && break
  sleep 1
done
deskmcp_start_chrome "http://127.0.0.1:$DESKMCP_FIXTURE_PORT/" || exit 1

status=0
python3 -I "$R/mcp/stdio_client.py" \
  --argv '["node","dist/index.js"]' --cwd "$TMP/mcp-vnc" \
  --run-root "$RUN_ROOT" --server-log "$RUN_ROOT/vnc_server.log" || status=$?
echo "[adesk] VNC_PROTO_JOB=done status=$status vnc_port=$VNC_PORT"
exit "$status"
