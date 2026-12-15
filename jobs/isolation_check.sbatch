#!/bin/bash
# Aggregator: join concurrent allocation.json + manifest.json bundles.
#   DESKMCP_ISOLATION_JOBS="<comma-separated job ids>" sbatch --wait jobs/isolation_check.sbatch
#SBATCH --job-name=deskmcp-isolation-check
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
trap 'python3 -I -B "$R/jobs/allocate.py" --run-root "$RUN_ROOT" --release || true' EXIT

python3 -I -B "$R/evals/isolation_check.py" \
  --runs-dir "$DESKMCP_SCRATCH/runs" --out "$RUN_ROOT/isolation.json"
status=$?
python3 -I "$R/agent/provenance.py" --run-root "$RUN_ROOT" \
  --task "concurrency isolation aggregator" || status=1
echo "ISOLATION_CHECK=done status=$status report=$RUN_ROOT/isolation.json"
exit "$status"
