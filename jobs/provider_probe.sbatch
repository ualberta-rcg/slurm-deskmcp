#!/bin/bash
# Step-4 acceptance: syntax + router/provider self-tests, then a status-only
# Squid allowlist probe of the GLM host extracted IN-JOB from settings.json.zai.max.
# No token value is read by an agent session, printed, or passed on any command
# line. The probe verdict is fail-closed unless a shape is actually decided.
#   sbatch jobs/provider_probe.sbatch
#SBATCH --job-name=deskmcp-provider-probe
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
status=0
cleanup(){ python3 -I -B "$R/jobs/allocate.py" --run-root "$RUN_ROOT" --release || true; }
trap cleanup EXIT

SENTINEL="ADESK_FAKE_TOKEN_7f3c91e0b4a"
export DESKMCP_FAKE_TOKEN="$SENTINEL"
LOG=/scratch/rahimk/slurm-deskmcp/logs/${SLURM_JOB_NAME}_${SLURM_JOB_ID}.out

echo "=== in-job syntax gate over the step-4 provider/router layer ==="
python3 -I -B -c 'import ast,sys; [ast.parse(open(f).read(), f) for f in sys.argv[1:]]' \
  "$R/jobs/provider_probe.py" "$R/router/providers.py" "$R/router/router.py" \
  "$R/router/catalog.py" "$R/router/retry.py" \
  "$R/router/adapters/__init__.py" "$R/router/adapters/openai_compat.py" \
  "$R/router/adapters/anthropic_compat.py" "$R/agent/loop.py" \
  "$R/agent/budget.py" "$R/mcp/server.py" "$R/jobs/zai_child.py" || exit 1

echo "=== conf + env self-tests (external route must stay gated) ==="
python3 -I -B "$R/router/providers.py" --self-test || status=1
python3 -I -B "$R/router/router.py" --self-test || status=1
python3 -I -B "$R/router/retry.py" --self-test || status=1
python3 -I -B "$R/agent/budget.py" --self-test || status=1
python3 -I -B "$R/agent/approvals.py" --self-test || status=1
python3 -I -B "$R/mcp/client.py" --self-test || status=1
python3 -I -B "$R/router/providers.py" --redacted-view > "$RUN_ROOT/providers.json" || status=1

echo "=== host-only, redaction-filtered settings extraction + status-only reach ==="
python3 -I -B "$R/jobs/provider_probe.py" --run-root "$RUN_ROOT" || status=1
if [ -f "$RUN_ROOT/provider_host.env" ]; then
  # Host-only value; no token on argv, --export, or in any log.
  source "$RUN_ROOT/provider_host.env"
fi
python3 -I -B "$R/router/providers.py" --redacted-view \
  > "$RUN_ROOT/providers_with_host.json" || status=1
DESKMCP_EXTERNAL_CALLS=1 DESKMCP_PROVIDER_ZAI_EGRESS_VERIFIED=1 \
  python3 -I -B "$R/router/providers.py" --redacted-view \
  > "$RUN_ROOT/providers_probe_verdict.json" || status=1
python3 -I -B -c 'import json,sys; d=json.load(open(sys.argv[1])); z=[p for p in d["providers"] if p["id"]=="zai"][0]; print("EGRESS_GATE usable=%s shape_verified=%s kind=%s chat_path=%s" % (z["usable"],z["shape_verified"],z["kind"],z["chat_path"]))' \
  "$RUN_ROOT/providers_probe_verdict.json" || status=1

echo "=== provenance + redaction self-test ==="
python3 -I "$R/agent/provenance.py" --run-root "$RUN_ROOT" \
  --task "provider config and status-only egress probe" || status=1
[ -f "$LOG" ] || { echo "REDACTION_SELF_TEST=LEAK"; status=1; }
if grep -q "$SENTINEL" "$LOG" 2>/dev/null || \
   grep -rq "$SENTINEL" "$RUN_ROOT" 2>/dev/null; then
  echo "REDACTION_SELF_TEST=LEAK"; status=1
else
  echo "REDACTION_SELF_TEST=CLEAN"
fi
echo "PROVIDER_PROBE=done status=$status bundle=$RUN_ROOT"
exit "$status"
