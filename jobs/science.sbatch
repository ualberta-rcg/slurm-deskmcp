#!/bin/bash
# Lessen 1950 known-answer science task with four programmatic physics gates.
#   sbatch jobs/science.sbatch
#SBATCH --job-name=deskmcp-science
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
SOLVER="$R/evals/science/lessen-1950/solve.py"

module --force purge >/dev/null 2>&1 || true
module load StdEnv/2026 >/dev/null 2>&1
module load scipy-stack/2026b >/dev/null 2>&1
echo "[science] python=$(python3 --version 2>&1) numpy=$(python3 -c 'import numpy; print(numpy.__version__)')"

# Syntax gate before the run, no bytecode written into the project tree.
python3 -I -c 'import ast,sys; ast.parse(open(sys.argv[1]).read())' "$SOLVER" || exit 1

ALPHA=${DESKMCP_SCIENCE_ALPHA:-1}
REFERENCE=${DESKMCP_SCIENCE_REFERENCE:-0.26471842}
echo "[science] alpha=$ALPHA reference=$REFERENCE (public numbers, no credentials)"
status=0
if [ "${DESKMCP_SCIENCE_PROBE:-0}" = "1" ]; then
  python3 -I "$SOLVER" --run-dir "$RUN_ROOT/science" \
    --alpha-sweep 1.0,1.005,1.01,1.015,1.02056,1.025,1.03 || status=$?
else
  python3 -I "$SOLVER" --run-dir "$RUN_ROOT/science" \
    --alpha "$ALPHA" --reference "$REFERENCE" || status=$?
fi
python3 -I "$R/agent/provenance.py" --run-root "$RUN_ROOT" \
  --task "Lessen 1950 known-answer case" || echo "[science] provenance reported a concern"
echo "[science] SCIENCE_JOB=done status=$status bundle=$RUN_ROOT"
exit "$status"
