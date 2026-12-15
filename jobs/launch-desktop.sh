#!/bin/bash
# In-job launcher: one Slurm job == one isolated desktop + MCP sidecar + agent.
# Sourced/executed by jobs/desktop.sbatch. No system changes, no ~/.config
# writes, no credential reads, no non-loopback listeners.
set +x
umask 077
source /project/aip-rahimk/slurm-deskmcp/jobs/env.sh
DESKMCP_ROOT=/project/aip-rahimk/slurm-deskmcp
DESKMCP_PIDS=()
FINALIZED=0

log(){ printf '[deskmcp:%s] %s\n' "$1" "${*:2}"; }

finalize(){
  [ "$FINALIZED" = 1 ] && return
  FINALIZED=1
  # ffmpeg needs SIGINT to write the MP4 moov atom before we tear down the screen.
  if [ -n "${DESKMCP_FFMPEG_PID:-}" ]; then
    kill -INT "$DESKMCP_FFMPEG_PID" 2>/dev/null || true
    for i in 1 2 3 4 5; do kill -0 "$DESKMCP_FFMPEG_PID" 2>/dev/null || break; sleep 1; done
  fi
  for pid in "${DESKMCP_PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
  sleep 1
  for pid in "${DESKMCP_PIDS[@]}"; do kill -9 "$pid" 2>/dev/null || true; done
  if [ -s "$RUN_ROOT/session.mp4" ]; then
    log main "frames=$(ffprobe -v error -select_streams v:0 -count_frames -show_entries stream=nb_read_frames -of csv=p=0 "$RUN_ROOT/session.mp4" 2>/dev/null || echo FAILED)"
  fi
  python3 -I -B "$DESKMCP_ROOT/jobs/allocate.py" --run-root "$RUN_ROOT" --release \
    || log main "claim release reported kept claims"
  python3 -I "$DESKMCP_ROOT/agent/provenance.py" --run-root "$RUN_ROOT" \
    --task "${DESKMCP_TASK:-}" || log main "provenance reported a redaction concern"
  log main "bundle=$RUN_ROOT"
}
trap finalize EXIT

# --- modules (spider-verified; StdEnv/2026 is a prerequisite of apptainer) ---
module --force purge >/dev/null 2>&1 || true
module load StdEnv/2026 >/dev/null 2>&1 || log main "StdEnv/2026 unavailable (continuing)"
module load python/3.14.7 >/dev/null 2>&1 || log main "python/3.14.7 unavailable (using system python3)"
log main "python=$(python3 --version 2>&1) job=$SLURM_JOB_ID node=$SLURM_NODELIST display=:$DISP"

source "$DESKMCP_ROOT/desktop/launchers.sh"

# --- allocator-assigned ports + MCP token (0600, never printed) ---
: "${DESKMCP_FIXTURE_PORT:?jobs/allocate.py must set DESKMCP_FIXTURE_PORT}"
: "${MCP_PORT:?jobs/allocate.py must set MCP_PORT}"
: "${CDP_PORT:?jobs/allocate.py must set CDP_PORT}"
MCP_TOKEN_FILE=$TMP/mcp.token
(umask 077; head -c 24 /dev/urandom | base64 | tr -d '/+=' | head -c 16 > "$MCP_TOKEN_FILE")
export DESKMCP_MCP_TOKEN_FILE=$MCP_TOKEN_FILE

deskmcp_start_display || exit 1
# A live X display is not proof of ownership; check the claim and lock PID.
python3 -I -B "$DESKMCP_ROOT/jobs/verify_claims.py" || exit 1
deskmcp_start_xfce || exit 1

python3 -I "$DESKMCP_ROOT/evals/fixtures/server.py" --port "$DESKMCP_FIXTURE_PORT" \
  --run-dir "$RUN_ROOT" > "$RUN_ROOT/fixture.log" 2>&1 &
DESKMCP_PIDS+=($!)
for i in $(seq 1 10); do
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$DESKMCP_FIXTURE_PORT/health" && break
  sleep 1
done
log main "fixture_http=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://127.0.0.1:$DESKMCP_FIXTURE_PORT/" || echo blocked)"

deskmcp_start_chrome "http://127.0.0.1:$DESKMCP_FIXTURE_PORT/" || exit 1
deskmcp_start_recording

# --- live Aleph catalog -> capability index (no key printed, no key in JSON) ---
if [ -f "$DESKMCP_ROOT/router/catalog.py" ] && [ -n "${TYK_KEY:-}" ]; then
  python3 -I "$DESKMCP_ROOT/router/catalog.py" --out "$RUN_ROOT/catalog.json" \
    > "$RUN_ROOT/catalog.log" 2>&1 || log main "catalog fetch failed; using empty catalog"
fi
if [ ! -s "$RUN_ROOT/catalog.json" ]; then
  printf '{"models": [], "note": "catalog unavailable; router tools operate on an empty index"}\n' \
    > "$RUN_ROOT/catalog.json"
fi

# --- MCP sidecar + contract smoke ---
python3 -I "$DESKMCP_ROOT/mcp/server.py" --port "$MCP_PORT" \
  --run-root "$RUN_ROOT" --token-file "$MCP_TOKEN_FILE" > "$RUN_ROOT/mcp.log" 2>&1 &
DESKMCP_PIDS+=($!)
for i in $(seq 1 15); do
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$MCP_PORT/health" && break
  sleep 1
done
curl -s -o /dev/null --max-time 3 "http://127.0.0.1:$MCP_PORT/health" || {
  log main "MCP sidecar failed; see $RUN_ROOT/mcp.log"; exit 1; }
# Full ownership gate: claims, X lock PID, and /health token echoes from both
# loopback services. A foreign process on a reused port cannot satisfy this.
python3 -I -B "$DESKMCP_ROOT/jobs/verify_claims.py" --health || exit 1
python3 -I "$DESKMCP_ROOT/mcp/client.py" --self-test || log main "client self-test FAILED"
if [ "${DESKMCP_WEB_SEARCH:-0}" = "1" ]; then
  # Headful Chrome web-search drive through the MCP tools + CDP readback.
  python3 -I -c 'import ast,sys; [ast.parse(open(f).read(), f) for f in sys.argv[1:]]' \
    "$DESKMCP_ROOT/mcp/cdp.py" "$DESKMCP_ROOT/mcp/extra_tests.py" \
    "$DESKMCP_ROOT/mcp/web_search.py" "$DESKMCP_ROOT/mcp/server.py" \
    || { log main "python syntax gate failed"; exit 1; }
  python3 -I "$DESKMCP_ROOT/mcp/web_search.py" --url "http://127.0.0.1:$MCP_PORT/mcp" \
    --run-root "$RUN_ROOT" --query "${DESKMCP_SEARCH_QUERY:-pixhawk}" \
    || log main "web search had failures (see above)"
elif [ "${DESKMCP_EXTRA_TESTS:-0}" = "1" ]; then
  # In-job syntax gate (no bytecode written into project space).
  python3 -I -c 'import ast,sys; [ast.parse(open(f).read(), f) for f in sys.argv[1:]]' \
    "$DESKMCP_ROOT/mcp/cdp.py" "$DESKMCP_ROOT/mcp/extra_tests.py" "$DESKMCP_ROOT/mcp/server.py" \
    || { log main "python syntax gate failed"; exit 1; }
  # Extra acceptance suite: CDP lifecycle, live headful browse, allowlist probe.
  python3 -I "$DESKMCP_ROOT/mcp/extra_tests.py" --url "http://127.0.0.1:$MCP_PORT/mcp" \
    --run-root "$RUN_ROOT" || log main "extra test suite had failures (see above)"
else
  python3 -I "$DESKMCP_ROOT/mcp/smoke.py" --url "http://127.0.0.1:$MCP_PORT/mcp" \
    --run-root "$RUN_ROOT" || log main "MCP smoke had failures (see above)"
fi

# --- agent loop (only when a key is available in the job env) ---
if [ "${DESKMCP_EXTRA_TESTS:-0}" = "1" ] || [ "${DESKMCP_WEB_SEARCH:-0}" = "1" ]; then
  log main "agent loop skipped (test suite mode)"
elif [ "${DESKMCP_RUN_AGENT:-0}" = "1" ] && [ -n "${TYK_KEY:-}" ]; then
  DESKMCP_TASK=${DESKMCP_TASK:-"Open the local fixture, type 'adesk' into the name field, submit it, and report the resulting #out text using the connector tools."}
  python3 -I "$DESKMCP_ROOT/agent/loop.py" --task "$DESKMCP_TASK" \
    --mcp-url "http://127.0.0.1:$MCP_PORT/mcp" --run-root "$RUN_ROOT"
else
  log main "agent loop skipped (DESKMCP_RUN_AGENT=${DESKMCP_RUN_AGENT:-0}, key present=$([ -n "${TYK_KEY:-}" ] && echo yes || echo no))"
  python3 -I "$DESKMCP_ROOT/agent/loop.py" --dry-run \
    --mcp-url "http://127.0.0.1:$MCP_PORT/mcp" --run-root "$RUN_ROOT"
fi
