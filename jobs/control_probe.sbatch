#!/bin/bash
# Step-3 acceptance: syntax, capability gating, ctypes XTEST, images,
# semconv events, and stdio/Unix peer round trips -- all inside one Slurm job.
#   sbatch jobs/control_probe.sbatch
#SBATCH --job-name=deskmcp-control-probe
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=8G
#SBATCH --time=00:30:00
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

# Fake token in the environment; if it shows up anywhere, a dump leaked.
SENTINEL="ADESK_FAKE_TOKEN_7f3c91e0b4a"
export DESKMCP_FAKE_TOKEN="$SENTINEL"
LOG=/scratch/rahimk/slurm-deskmcp/logs/${SLURM_JOB_NAME}_${SLURM_JOB_ID}.out

echo "=== in-job syntax gate over the v2 control layer ==="
python3 -I -B -c 'import ast,sys; [ast.parse(open(f).read(), f) for f in sys.argv[1:]]' \
  "$R/mcp/registry.py" "$R/mcp/x11.py" "$R/mcp/browser.py" "$R/mcp/a11y.py" \
  "$R/mcp/images.py" "$R/mcp/apps.py" "$R/mcp/events.py" "$R/mcp/capabilities.py" \
  "$R/mcp/stdio_server.py" "$R/mcp/unix_server.py" "$R/mcp/transport.py" \
  "$R/mcp/peer_client.py" "$R/mcp/control_test.py" "$R/mcp/server.py" \
  "$R/mcp/client.py" || exit 1

echo "=== allocated display + ownership-verified services ==="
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
# Node-local peer transport: 0600 socket + token file, paths-only connection.yml.
python3 -I -B "$R/mcp/unix_server.py" --run-root "$RUN_ROOT" \
  > "$RUN_ROOT/unix_server.log" 2>&1 &
PIDS+=($!)
for i in $(seq 1 15); do
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$DESKMCP_FIXTURE_PORT/health" && \
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$MCP_PORT/health" && \
  grep -q unix_listening "$RUN_ROOT/unix_server.log" && break
  sleep 1
done
python3 -I -B "$R/jobs/verify_claims.py" --health || exit 1

echo "=== registry / capabilities / fail-closed ==="
python3 -I "$R/mcp/client.py" --self-test || status=1
python3 -I "$R/agent/approvals.py" --self-test || status=1
python3 -I -B "$R/mcp/capabilities.py" --run-root "$RUN_ROOT" --doctor || status=1
DESKMCP_CAPABILITIES=core,not_a_group python3 -I -B -c \
  'import sys; sys.path.insert(0,"'"$R"'/mcp"); import registry; g,u=registry.configured_groups(); assert g==frozenset({"core"}) and u==["not_a_group"]; t=[x["name"] for x in registry.tools_list()]; assert "desktop.click" not in t and "app.launch" not in t; print("FAIL_CLOSED_GATE=PASS unknown=1 groups=core tools=%d" % len(t))' \
  || status=1

echo "=== real control layer through /mcp ==="
python3 -I -B "$R/mcp/control_test.py" \
  --url "http://127.0.0.1:$MCP_PORT/mcp" --token-file "$DESKMCP_MCP_TOKEN_FILE" \
  --run-root "$RUN_ROOT" || status=1

echo "=== inter-AI transports ==="
python3 -I -B "$R/mcp/peer_client.py" --run-root "$RUN_ROOT" || status=1

echo "=== provenance + redaction self-test ==="
python3 -I "$R/agent/provenance.py" --run-root "$RUN_ROOT" \
  --task "v2 control layer and inter-AI transport probe" || status=1
[ -f "$LOG" ] || { echo "REDACTION_SELF_TEST=LEAK"; status=1; }
if grep -q "$SENTINEL" "$LOG" 2>/dev/null || \
   grep -rq "$SENTINEL" "$RUN_ROOT" 2>/dev/null; then
  echo "REDACTION_SELF_TEST=LEAK"; status=1
else
  echo "REDACTION_SELF_TEST=CLEAN"
fi
echo "CONTROL_PROBE=done status=$status bundle=$RUN_ROOT"
exit "$status"
