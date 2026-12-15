#!/bin/bash
# SWARM-LITE acceptance: four isolated desktops, four independent tasks.
#   sbatch --array=0-3 jobs/swarm_lite.sbatch
# env.sh derives DISPLAY/ports/$TMP/$RUN_ROOT from job id AND array task id,
# so two array tasks on the same node cannot collide.
#SBATCH --job-name=deskmcp-swarm
#SBATCH --array=0-3
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=12G
#SBATCH --time=00:30:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%A_%a.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%A_%a.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only).

set +x
umask 077
TASKS=(
  "Open the local fixture and report the page title."
  "Type 'adesk' into the name field, submit it, and report the #out text."
  "Save a text file containing 'hello' into the run directory."
  "Set the spreadsheet-like cell value to 42 and read it back."
)
export DESKMCP_TASK="${TASKS[${SLURM_ARRAY_TASK_ID:-0}]}"
export DESKMCP_RUN_AGENT=${DESKMCP_RUN_AGENT:-0}
exec bash /project/aip-rahimk/slurm-deskmcp/jobs/launch-desktop.sh
