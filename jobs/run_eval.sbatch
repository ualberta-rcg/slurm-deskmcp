#!/bin/bash
# One short CPU job bundles all self-tests + the deterministic fixture suite.
#SBATCH --job-name=adesk-eval
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=8G
#SBATCH --time=00:20:00
#SBATCH --output=/scratch/rahimk/agent-desktop/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/agent-desktop/logs/%x_%j.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only).

source /project/aip-rahimk/agent-desktop-ood/jobs/env.sh
set -e   # a failing self-test must fail the job, not hide in stderr
R=$ADESK_ROOT
trap 'python3 -I -B "$R/jobs/allocate.py" --run-root "$RUN_ROOT" --release || true' EXIT
: "${ADESK_EVAL_PORTS:?jobs/allocate.py must set ADESK_EVAL_PORTS}"
umask 077

echo "=== stdlib self-tests (no network, no credentials) ==="
python3 -I "$R/evals/checkers.py" --self-test
python3 -I "$R/router/router.py" --self-test
python3 -I "$R/router/retry.py" --self-test
python3 -I "$R/mcp/client.py" --self-test
python3 -I "$R/agent/approvals.py" --self-test
python3 -I "$R/agent/budget.py" --self-test
python3 -I "$R/mcp/server.py" --port 0 --dump-tools "$RUN_ROOT/tools.json" || true

echo "=== deterministic fixtures (programmatic checkers) ==="
status=0
python3 -I -B "$R/evals/run_suite.py" --tasks-dir "$R/evals/tasks" \
  --run-dir "$RUN_ROOT/evals" --server-ports "$ADESK_EVAL_PORTS" \
  --results "$RUN_ROOT/evals/summary.json" || status=$?

echo "=== provenance ==="
python3 -I "$R/agent/provenance.py" --run-root "$RUN_ROOT" --task "fixture suite"
echo "EVAL_JOB=done status=$status bundle=$RUN_ROOT"
exit "$status"
