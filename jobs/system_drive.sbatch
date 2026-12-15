#!/bin/bash
# v4 thorough deskmcp system drive: allocated Xvfb/XFCE desktop, headful
# Chrome/CDP, capability-gated MCP, an in-job wheelhouse install, app sweep,
# browser multi-tab sweep, fixture ladder through MCP tools, and the existing
# acceptance suites. Additive gates only; no gate loosening, no system config.
#   sbatch jobs/system_drive.sbatch
#SBATCH --job-name=deskmcp-system-drive
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=01:30:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only).

source /project/aip-rahimk/slurm-deskmcp/jobs/env.sh
set +x
umask 077
R=$DESKMCP_ROOT
DESKMCP_PIDS=()
status=0
SENTINEL="ADESK_FAKE_TOKEN_7f3c91e0b4a"
export DESKMCP_FAKE_TOKEN="$SENTINEL"
LOG=/scratch/rahimk/slurm-deskmcp/logs/${SLURM_JOB_NAME}_${SLURM_JOB_ID}.out
export DESKMCP_CAPABILITIES=core,xtest,cdp,images,a11y,apps
export DESKMCP_SOM=1
export DESKMCP_ALWAYS_UP_ONLY=1
export DESKMCP_EXTERNAL_CALLS=0     # screen-derived content stays on-cluster

stop_recording(){
  if [ -n "${DESKMCP_FFMPEG_PID:-}" ]; then
    kill -INT "$DESKMCP_FFMPEG_PID" 2>/dev/null || true
    for i in 1 2 3 4 5; do kill -0 "$DESKMCP_FFMPEG_PID" 2>/dev/null || break; sleep 1; done
    unset DESKMCP_FFMPEG_PID
  fi
}
stop_services(){
  stop_recording
  # Kill only processes this job started, clients before the X server, and wait
  # for them to exit: their log files must be settled BEFORE provenance hashes
  # them. 2986404 saw three manifest_hash mismatches because cleanup killed
  # Xvfb after the manifest, so Chrome/XFCE/xterm appended X-connection errors.
  local pid i alive
  for pid in $(python3 -I -B -c 'import json,sys; print(" ".join(str(e["pid"]) for e in json.load(open(sys.argv[1])).get("launched", [])))' \
               "$RUN_ROOT/apps.json" 2>/dev/null); do
    kill "$pid" 2>/dev/null || true
  done
  for ((i=${#DESKMCP_PIDS[@]}-1; i>=0; i--)); do
    [ "${DESKMCP_PIDS[i]}" = "${DESKMCP_DISPLAY_PID:-}" ] && continue
    kill "${DESKMCP_PIDS[i]}" 2>/dev/null || true
  done
  for i in 1 2 3 4 5; do
    alive=0
    for pid in "${DESKMCP_PIDS[@]}"; do
      [ "$pid" = "${DESKMCP_DISPLAY_PID:-}" ] && continue
      kill -0 "$pid" 2>/dev/null && alive=1
    done
    [ "$alive" = 0 ] && break
    sleep 1
  done
  for pid in "${DESKMCP_PIDS[@]}"; do
    [ "$pid" = "${DESKMCP_DISPLAY_PID:-}" ] || kill -9 "$pid" 2>/dev/null || true
  done
  if [ -n "${DESKMCP_DISPLAY_PID:-}" ]; then
    kill "$DESKMCP_DISPLAY_PID" 2>/dev/null || true
    for i in 1 2 3 4 5; do kill -0 "$DESKMCP_DISPLAY_PID" 2>/dev/null || break; sleep 1; done
    kill -9 "$DESKMCP_DISPLAY_PID" 2>/dev/null || true
  fi
  DESKMCP_PIDS=()
}
cleanup(){
  stop_services
  python3 -I -B "$R/jobs/allocate.py" --run-root "$RUN_ROOT" --release || true
}
trap cleanup EXIT

# TYK_KEY (if present) is sourced only in a subshell that execs the child.
with_key() (
  set +x
  if [ -f "$HOME/.aleph_tyk.env" ]; then source "$HOME/.aleph_tyk.env"; fi
  exec "$@"
)

echo "=== module spider (verify versions before load) ==="
module --force purge >/dev/null 2>&1 || true
module spider StdEnv/2026 python/3.14.7 scipy-stack/2026b gnuplot/6.0.3 ffmpeg/9.0.2 \
  > "$RUN_ROOT/module_spider.log" 2>&1 || echo "[apps] module spider reported a concern"
for m in StdEnv/2026 python/3.14.7 scipy-stack/2026b gnuplot/6.0.3 ffmpeg/9.0.2; do
  module load "$m" >/dev/null 2>&1 || echo "[apps] module $m unavailable"
done
# desktop/launchers.sh later prepends /usr/bin to PATH (XFCE launcher cleanup),
# so capture the module python BEFORE sourcing it for the scipy-stack plot.
MODULE_PYTHON=$(command -v python3)
echo "MODPY=$MODULE_PYTHON"

echo "=== in-job syntax gate over the system-drive layer ==="
python3 -I -B -c 'import ast,sys; [ast.parse(open(f).read(), f) for f in sys.argv[1:]]' \
  "$R/mcp/system_drive.py" "$R/mcp/client.py" "$R/mcp/cdp.py" \
  "$R/mcp/extra_tests.py" "$R/mcp/apps_test.py" "$R/evals/checkers.py" \
  "$R/evals/apps_checkers.py" "$R/jobs/cost_probe.py" || exit 1

echo "=== in-job software install (Alliance wheelhouse, --no-index) ==="
VENV=$DESKMCP_SCRATCH/venvs/system_drive_${SLURM_JOB_ID}_$DESKMCP_ALLOC_ID
mkdir -p "$DESKMCP_SCRATCH/venvs"
WHEEL=${DESKMCP_WHEEL:-six}          # package NAME only; version from wheelhouse
if command -v virtualenv >/dev/null 2>&1; then
  if timeout 120 virtualenv --no-download "$VENV" > "$RUN_ROOT/install.log" 2>&1 && \
     timeout 120 "$VENV/bin/pip" install --no-index --no-cache-dir "$WHEEL" \
       >> "$RUN_ROOT/install.log" 2>&1 && \
     "$VENV/bin/python" -B -c "import $WHEEL; print('IMPORT_OK')" \
       >> "$RUN_ROOT/install.log" 2>&1; then
    echo "INSTALL_GATE=PASS wheel=$WHEEL venv=$VENV"
  else
    echo "INSTALL_GATE=FAIL reason=wheelhouse_unavailable wheel=$WHEEL"
    echo "WHEELHOUSE_UNAVAILABLE log=$RUN_ROOT/install.log"
    status=1                         # honest negative; never loosen the gate
  fi
else
  echo "INSTALL_GATE=FAIL reason=virtualenv_missing"
  status=1
fi

echo "=== allocated desktop + ownership-verified services ==="
source "$R/desktop/launchers.sh"
: "${DESKMCP_FIXTURE_PORT:?allocator must set DESKMCP_FIXTURE_PORT}"
: "${MCP_PORT:?allocator must set MCP_PORT}"
: "${CDP_PORT:?allocator must set CDP_PORT}"
MCP_TOKEN_FILE=$TMP/mcp.token
(umask 077; head -c 24 /dev/urandom | base64 | tr -d '/+=' | head -c 16 > "$MCP_TOKEN_FILE")
export DESKMCP_MCP_TOKEN_FILE=$MCP_TOKEN_FILE

deskmcp_start_display || exit 1
python3 -I -B "$R/jobs/verify_claims.py" || exit 1
deskmcp_start_xfce || exit 1
python3 -I -B "$R/evals/fixtures/server.py" --port "$DESKMCP_FIXTURE_PORT" \
  --run-dir "$RUN_ROOT" > "$RUN_ROOT/fixture.log" 2>&1 &
FIXTURE_PID=$!
DESKMCP_PIDS+=($FIXTURE_PID)
# The fixture ladder retires this shared server and starts one per task, so
# each deterministic checker sees a fresh fixture_state.json.
export DESKMCP_FIXTURE_PID=$FIXTURE_PID
deskmcp_start_chrome "http://127.0.0.1:$DESKMCP_FIXTURE_PORT/" || exit 1
deskmcp_start_recording "$RUN_ROOT/apps_session.mp4"

python3 -I "$R/mcp/server.py" --port "$MCP_PORT" --run-root "$RUN_ROOT" \
  --token-file "$MCP_TOKEN_FILE" > "$RUN_ROOT/mcp.log" 2>&1 &
DESKMCP_PIDS+=($!)
python3 -I -B "$R/mcp/unix_server.py" --run-root "$RUN_ROOT" \
  > "$RUN_ROOT/unix_server.log" 2>&1 &
DESKMCP_PIDS+=($!)
for i in $(seq 1 20); do
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$DESKMCP_FIXTURE_PORT/health" && \
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$MCP_PORT/health" && \
  grep -q unix_listening "$RUN_ROOT/unix_server.log" && break
  sleep 1
done
python3 -I -B "$R/jobs/verify_claims.py" --health || exit 1
python3 -I -B "$R/mcp/capabilities.py" --run-root "$RUN_ROOT" --doctor || status=1
python3 -I -B "$R/mcp/client.py" --self-test || status=1
python3 -I -B "$R/agent/approvals.py" --self-test || status=1

echo "=== capabilities catalog (child-only key) + measured plot from scipy-stack ==="
with_key python3 -I -B "$R/router/catalog.py" --out "$RUN_ROOT/catalog.json" \
  --always-up > "$RUN_ROOT/catalog.log" 2>&1 || echo "[apps] catalog fetch failed"
# No -I here: it implies -E, ignoring scipy-stack's PYTHONPATH. Use the
# module python captured before launchers.sh prepended /usr/bin to PATH;
# 2985971 and 2986135 both hit ModuleNotFoundError from the harness, not CVMFS.
"$MODULE_PYTHON" -B -c 'import sys; import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt; import numpy as np; x=np.linspace(0,6.28,200); plt.plot(x,np.sin(x)); plt.title("adesk scipy-stack plot"); plt.savefig(sys.argv[1],dpi=90)' \
  "$RUN_ROOT/plot.png" || status=1

echo "=== v1 extra suite (keyring fix, real browse, 16 legacy gates still hard) ==="
python3 -I -B "$R/mcp/extra_tests.py" --url "http://127.0.0.1:$MCP_PORT/mcp" \
  --run-root "$RUN_ROOT" || status=1

echo "=== v2 app drive: launch and USE apps through MCP ==="
python3 -I -B "$R/mcp/apps_test.py" --url "http://127.0.0.1:$MCP_PORT/mcp" \
  --token-file "$MCP_TOKEN_FILE" --run-root "$RUN_ROOT" || status=1

echo "=== inter-AI transports ==="
python3 -I -B "$R/mcp/peer_client.py" --run-root "$RUN_ROOT" || status=1

echo "=== multi-model cost drive (public task text only) ==="
with_key python3 -I -B "$R/jobs/cost_probe.py" --run-root "$RUN_ROOT" || status=1

echo "=== additive system drive: app sweep, CDP multi-tab, fixture ladder ==="
python3 -I -B "$R/mcp/system_drive.py" --url "http://127.0.0.1:$MCP_PORT/mcp" \
  --token-file "$MCP_TOKEN_FILE" --run-root "$RUN_ROOT" \
  --fixture-port "$DESKMCP_FIXTURE_PORT" || status=1

echo "=== stop recording, then count real frames ==="
stop_recording
python3 -I -B "$R/evals/apps_checkers.py" --run-root "$RUN_ROOT" --finalize || status=1

echo "=== stop services, then hash settled logs in provenance ==="
stop_services
seff "$SLURM_JOB_ID" > "$RUN_ROOT/seff.txt" 2>&1 || true
echo "=== provenance + redaction self-test ==="
python3 -I "$R/agent/provenance.py" --run-root "$RUN_ROOT" \
  --task "thorough deskmcp system drive: apps, browsers, control, install, fixtures" || status=1
[ -f "$LOG" ] || { echo "REDACTION_SELF_TEST=LEAK"; status=1; }
if grep -q "$SENTINEL" "$LOG" 2>/dev/null || \
   grep -rq "$SENTINEL" "$RUN_ROOT" 2>/dev/null; then
  echo "REDACTION_SELF_TEST=LEAK"; status=1
else
  echo "REDACTION_SELF_TEST=CLEAN"
fi
echo "=== core artifact gate (a green exit code is not a result) ==="
artifact_missing=0
for f in tools.json capabilities.json cost.json events.jsonl manifest.json; do
  [ -s "$RUN_ROOT/$f" ] || { echo "ARTIFACT_GATE=FAIL missing=$f"; artifact_missing=1; }
done
if [ "$artifact_missing" = 0 ]; then echo "ARTIFACT_GATE=PASS files=5"; else status=1; fi
echo "SYSTEM_DRIVE_JOB=done status=$status bundle=$RUN_ROOT"
exit "$status"
