#!/bin/bash
# Capability-routed multi-model acceptance: >=3 roles, >=3 distinct routes,
# >=3 configured provider entries and a redacted (name-only) provider view.
#   sbatch jobs/router_probe.sbatch
#SBATCH --job-name=deskmcp-router-probe
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=4G
#SBATCH --time=00:20:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only).

set +x
umask 077
source /project/aip-rahimk/slurm-deskmcp/jobs/env.sh
R=$DESKMCP_ROOT
status=0
cleanup(){ python3 -I -B "$R/jobs/allocate.py" --run-root "$RUN_ROOT" --release || true; }
trap cleanup EXIT
SENTINEL="ADESK_FAKE_TOKEN_7f3c91e0b4a"
export DESKMCP_FAKE_TOKEN="$SENTINEL"
LOG=/scratch/rahimk/slurm-deskmcp/logs/${SLURM_JOB_NAME}_${SLURM_JOB_ID}.out

# Credential, if needed, only as a child-process env var.
with_key() (
  set +x
  if [ -f "$HOME/.aleph_tyk.env" ]; then source "$HOME/.aleph_tyk.env"; fi
  exec "$@"
)

module --force purge >/dev/null 2>&1 || true
module load StdEnv/2026 >/dev/null 2>&1
module load python/3.14.7 >/dev/null 2>&1

echo "=== router self-tests ==="
python3 -I -B "$R/router/providers.py" --self-test || status=1
python3 -I -B "$R/router/router.py" --self-test || status=1
python3 -I -B "$R/router/retry.py" --self-test || status=1
python3 -I -B "$R/router/providers.py" --redacted-view \
  > "$RUN_ROOT/providers.json" || status=1

with_key python3 -I "$R/router/catalog.py" --out "$RUN_ROOT/catalog.json" \
  --always-up > "$RUN_ROOT/catalog.log" 2>&1 || echo "[router] catalog fetch failed"
python3 -I "$R/router/route_probe.py" --catalog "$RUN_ROOT/catalog.json" \
  --out "$RUN_ROOT/router_probe.json" || status=$?

echo "=== >=3 roles through the shared provider-aware ranker ==="
for role in planning control perception summarize science; do
  python3 -I -B "$R/router/router.py" --catalog "$RUN_ROOT/catalog.json" \
    --role "$role" > "$RUN_ROOT/route_${role}.json" || status=1
  python3 -I -B -c 'import json,sys; d=json.load(open(sys.argv[1])); r=d["route"]; f=d["fallback_routes"]; print("ROUTER_ROLE role=%s provider=%s model=%s routes=%d frontier=%s" % (d["role"], r["provider"] if r else "none", r["model"] if r else "none", len(f), d["frontier"]))' \
    "$RUN_ROOT/route_${role}.json" || status=1
done
python3 -I -B -c '
import json,sys
roles=[sys.argv[1]+"/route_"+r+".json" for r in ("planning","control","perception","summarize","science")]
docs=[json.load(open(p)) for p in roles]
routes={(x["provider"],x["model"]) for d in docs for x in d["fallback_routes"]}
provs={p["id"] for p in docs[0]["providers"]}
ok=len(docs)>=3 and len(routes)>=3 and len(provs)>=3
print("ROUTER_PROBE_GATE=%s roles=%d providers=%d routes=%d frontier=%s" % ("PASS" if ok else "FAIL",len(docs),len(provs),len(routes),docs[0]["frontier"]))
sys.exit(0 if ok else 1)' "$RUN_ROOT" || status=1

python3 -I "$R/agent/provenance.py" --run-root "$RUN_ROOT" \
  --task "capability-routed multi-model probe" || echo "[router] provenance reported a concern"
[ -f "$LOG" ] || { echo "REDACTION_SELF_TEST=LEAK"; status=1; }
if grep -q "$SENTINEL" "$LOG" 2>/dev/null || \
   grep -rq "$SENTINEL" "$RUN_ROOT" 2>/dev/null; then
  echo "REDACTION_SELF_TEST=LEAK"; status=1
else
  echo "REDACTION_SELF_TEST=CLEAN"
fi
echo "[router] ROUTER_PROBE_JOB=done status=$status bundle=$RUN_ROOT"
exit "$status"
