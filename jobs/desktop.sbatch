#!/bin/bash
# v1 real desktop job: isolated XFCE + Chrome/CDP + MCP tools + agent loop.
#SBATCH --job-name=adesk
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=24G
#SBATCH --time=01:00:00
#SBATCH --output=/scratch/rahimk/agent-desktop/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/agent-desktop/logs/%x_%j.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only in v1).

# TYK_KEY is supplied by the in-job environment, never on the sbatch command
# line and never in --export. Set ADESK_RUN_AGENT=1 here to enable the model
# loop; the default is the key-free contract smoke path.
export ADESK_RUN_AGENT=${ADESK_RUN_AGENT:-0}
exec bash /project/aip-rahimk/agent-desktop-ood/jobs/launch-desktop.sh
