#!/bin/bash
# Headful Chrome web-search drive on an allocated deskmcp desktop.
#   sbatch jobs/web_search.sbatch
#   DESKMCP_SEARCH_QUERY=pixhawk sbatch jobs/web_search.sbatch
#SBATCH --job-name=deskmcp-web-search
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=8G
#SBATCH --time=00:30:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only).

export DESKMCP_WEB_SEARCH=1
export DESKMCP_SEARCH_QUERY=${DESKMCP_SEARCH_QUERY:-pixhawk}
export DESKMCP_CAPABILITIES=core,xtest,cdp,images,a11y
exec bash /project/aip-rahimk/slurm-deskmcp/jobs/launch-desktop.sh
