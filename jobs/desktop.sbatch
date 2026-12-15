#!/bin/bash
# v1 real desktop job: isolated XFCE + Chrome/CDP + MCP tools + agent loop.
#SBATCH --job-name=deskmcp
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=24G
#SBATCH --time=01:00:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only in v1).

# TYK_KEY is supplied by the in-job environment, never on the sbatch command
# line and never in --export. Set DESKMCP_RUN_AGENT=1 here to enable the model
# loop; the default is the key-free contract smoke path.
export DESKMCP_RUN_AGENT=${DESKMCP_RUN_AGENT:-0}
exec bash /project/aip-rahimk/slurm-deskmcp/jobs/launch-desktop.sh
