#!/bin/bash
# Extra acceptance suite: same desktop stack, headful Chrome/CDP, real browse.
#SBATCH --job-name=deskmcp-extra
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=24G
#SBATCH --time=01:00:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only in v1).

export DESKMCP_EXTRA_TESTS=1
exec bash /project/aip-rahimk/slurm-deskmcp/jobs/launch-desktop.sh
