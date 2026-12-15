#!/bin/bash
# Dedicated external-provider acceptance: one real GLM /v1/messages call with
# public tool specs and public task text only, plus status-only reach/shape
# verification. The Z.ai token is read IN-JOB by jobs/zai_child.py and passed
# only as a child-process env var; no key on argv / --export / logs.
#   sbatch jobs/external_probe.sbatch
#SBATCH --job-name=deskmcp-external-probe
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=4G
#SBATCH --time=00:20:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only).

source /project/aip-rahimk/slurm-deskmcp/jobs/env.sh
set +x
umask 077
R=$DESKMCP_ROOT
status=0
cleanup(){ python3 -I -B "$R/jobs/allocate.py" --run-root "$RUN_ROOT" --release || true; }
trap cleanup EXIT
SENTINEL="ADESK_FAKE_TOKEN_7f3c91e0b4a"
export DESKMCP_FAKE_TOKEN="$SENTINEL"
LOG=/scratch/rahimk/slurm-deskmcp/logs/${SLURM_JOB_NAME}_${SLURM_JOB_ID}.out

echo "=== in-job syntax gate over the external/GLM layer ==="
python3 -I -B -c 'import ast,sys; [ast.parse(open(f).read(), f) for f in sys.argv[1:]]' \
  "$R/jobs/external_probe.py" "$R/jobs/zai_child.py" "$R/jobs/provider_probe.py" \
  "$R/router/providers.py" "$R/router/router.py" \
  "$R/router/adapters/anthropic_compat.py" "$R/agent/loop.py" \
  "$R/mcp/events.py" "$R/mcp/client.py" || exit 1

echo "=== host-only, redaction-filtered settings extraction + status-only reach ==="
python3 -I -B "$R/jobs/provider_probe.py" --run-root "$RUN_ROOT" || status=1
if [ -f "$RUN_ROOT/provider_host.env" ]; then
  # Host-only URL + model NAME from safe facts; no token on argv or in logs.
  source "$RUN_ROOT/provider_host.env"
fi
DESKMCP_EXTERNAL_CALLS=1 DESKMCP_PROVIDER_ZAI_EGRESS_VERIFIED=1 \
  python3 -I -B "$R/router/providers.py" --redacted-view \
  > "$RUN_ROOT/providers_probe_verdict.json" || status=1
python3 -I -B -c 'import json,sys; d=json.load(open(sys.argv[1])); z=[p for p in d["providers"] if p["id"]=="zai"][0]; print("EGRESS_GATE usable=%s shape_verified=%s kind=%s chat_path=%s" % (z["usable"],z["shape_verified"],z["kind"],z["chat_path"])); sys.exit(0 if z["usable"] and z["shape_verified"] and z["kind"] in ("anthropic_compat","openai_compat") else 1)' \
  "$RUN_ROOT/providers_probe_verdict.json" || status=1

echo "=== real GLM call (public task text only) + measured cost.json ==="
if [ "$status" = 0 ]; then
  deskmcp_with_external_keys python3 -I -B "$R/jobs/external_probe.py" \
    --run-root "$RUN_ROOT" --public-only --beta "${DESKMCP_ZAI_BETA:-}" || status=1
else
  echo "EXTERNAL_RESULT ok=no problems=egress_gate_closed"
fi

echo "=== provenance + redaction self-test ==="
python3 -I "$R/agent/provenance.py" --run-root "$RUN_ROOT" \
  --task "dedicated Z.ai/GLM external-provider acceptance (public text only)" || status=1
[ -f "$LOG" ] || { echo "REDACTION_SELF_TEST=LEAK"; status=1; }
if grep -q "$SENTINEL" "$LOG" 2>/dev/null || \
   grep -rq "$SENTINEL" "$RUN_ROOT" 2>/dev/null; then
  echo "REDACTION_SELF_TEST=LEAK"; status=1
else
  echo "REDACTION_SELF_TEST=CLEAN"
fi
seff "$SLURM_JOB_ID" > "$RUN_ROOT/seff.txt" 2>&1 || true
echo "EXTERNAL_PROBE=done status=$status bundle=$RUN_ROOT"
exit "$status"
