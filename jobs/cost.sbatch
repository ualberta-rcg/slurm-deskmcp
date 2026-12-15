#!/bin/bash
# Step-4 multi-model cost acceptance: real public-text calls through the shared
# provider-aware router/adapters, plus MCP startup (exercises the router imports)
# and a dry-run agent contract. TYK_KEY is sourced in a subshell that immediately
# execs the child; it never enters the job's own environment or any command line.
#   sbatch jobs/cost.sbatch
#SBATCH --job-name=deskmcp-cost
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
SENTINEL="ADESK_FAKE_TOKEN_7f3c91e0b4a"
export DESKMCP_FAKE_TOKEN="$SENTINEL"
LOG=/scratch/rahimk/slurm-deskmcp/logs/${SLURM_JOB_NAME}_${SLURM_JOB_ID}.out

# Credential only as a child-process env var, never on argv / --export / logs.
with_key() (
  set +x
  if [ -f "$HOME/.aleph_tyk.env" ]; then source "$HOME/.aleph_tyk.env"; fi
  exec "$@"
)

echo "=== in-job syntax gate over the cost drive ==="
python3 -I -B -c 'import ast,sys; [ast.parse(open(f).read(), f) for f in sys.argv[1:]]' \
  "$R/jobs/cost_probe.py" "$R/agent/loop.py" "$R/router/router.py" \
  "$R/router/providers.py" "$R/router/adapters/openai_compat.py" \
  "$R/router/adapters/anthropic_compat.py" "$R/mcp/server.py" \
  "$R/jobs/zai_child.py" "$R/jobs/provider_probe.py" || exit 1

echo "=== catalog with always-up marking (child-only key) ==="
with_key python3 -I -B "$R/router/catalog.py" --out "$RUN_ROOT/catalog.json" \
  --always-up || status=1

echo "=== MCP startup + agent dry run ==="
Xvfb ":$DISP" -screen 0 1440x900x24 -nolisten tcp > "$RUN_ROOT/xvfb.log" 2>&1 &
DESKMCP_DISPLAY_PID=$!
export DESKMCP_DISPLAY_PID
PIDS+=("$DESKMCP_DISPLAY_PID")
for i in $(seq 1 10); do xdpyinfo -display ":$DISP" >/dev/null 2>&1 && break; sleep 1; done
(umask 077; head -c 24 /dev/urandom | base64 | tr -d '/+=' | head -c 16 > "$TMP/mcp.token")
export DESKMCP_MCP_TOKEN_FILE=$TMP/mcp.token
python3 -I -B "$R/evals/fixtures/server.py" --port "$DESKMCP_FIXTURE_PORT" \
  --run-dir "$RUN_ROOT" > "$RUN_ROOT/fixture.log" 2>&1 &
PIDS+=($!)
python3 -I "$R/mcp/server.py" --port "$MCP_PORT" --run-root "$RUN_ROOT" \
  --token-file "$DESKMCP_MCP_TOKEN_FILE" > "$RUN_ROOT/mcp.log" 2>&1 &
PIDS+=($!)
for i in $(seq 1 15); do
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$DESKMCP_FIXTURE_PORT/health" && \
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$MCP_PORT/health" && break
  sleep 1
done
python3 -I -B "$R/jobs/verify_claims.py" --health || status=1
python3 -I -B "$R/agent/loop.py" --dry-run --run-root "$RUN_ROOT" \
  --mcp-url "http://127.0.0.1:$MCP_PORT/mcp" || status=1
python3 -I -B "$R/mcp/capabilities.py" --run-root "$RUN_ROOT" --doctor || status=1

echo "=== redacted router.* tools through /mcp (no credentials in results) ==="
python3 -I -B "$R/mcp/client.py" --url "http://127.0.0.1:$MCP_PORT/mcp" \
  --token-file "$DESKMCP_MCP_TOKEN_FILE" --run-root "$RUN_ROOT" \
  --call router.report --args '{}' || status=1

echo "=== host-only, redaction-filtered settings extraction + status-only reach ==="
python3 -I -B "$R/jobs/provider_probe.py" --run-root "$RUN_ROOT" || status=1
if [ -f "$RUN_ROOT/provider_host.env" ]; then
  # Host-only URL + model NAME from safe facts; no token on argv or in logs.
  source "$RUN_ROOT/provider_host.env"
fi
DESKMCP_EXTERNAL_CALLS=1 DESKMCP_PROVIDER_ZAI_EGRESS_VERIFIED=1 \
  python3 -I -B "$R/router/providers.py" --redacted-view \
  > "$RUN_ROOT/providers_probe_verdict.json" || status=1
python3 -I -B -c 'import json,sys; d=json.load(open(sys.argv[1])); z=[p for p in d["providers"] if p["id"]=="zai"][0]; print("EGRESS_GATE usable=%s shape_verified=%s kind=%s chat_path=%s" % (z["usable"],z["shape_verified"],z["kind"],z["chat_path"]))' \
  "$RUN_ROOT/providers_probe_verdict.json" || status=1

echo "=== one public-text call per role, measured into cost.json ==="
# No DESKMCP_ALWAYS_UP_ONLY here: it would disable the always_up_only:false zai
# entry. deskmcp_with_external_keys provides both keys as child-process env vars.
deskmcp_with_external_keys python3 -I -B "$R/jobs/cost_probe.py" \
  --run-root "$RUN_ROOT" --require-external || status=1

echo "=== provenance + redaction self-test ==="
python3 -I "$R/agent/provenance.py" --run-root "$RUN_ROOT" \
  --task "multi-model cost-split acceptance (public task text only)" || status=1
[ -f "$LOG" ] || { echo "REDACTION_SELF_TEST=LEAK"; status=1; }
if grep -q "$SENTINEL" "$LOG" 2>/dev/null || \
   grep -rq "$SENTINEL" "$RUN_ROOT" 2>/dev/null; then
  echo "REDACTION_SELF_TEST=LEAK"; status=1
else
  echo "REDACTION_SELF_TEST=CLEAN"
fi
echo "COST_PROBE=done status=$status bundle=$RUN_ROOT"
exit "$status"
