#!/bin/bash
# Tiny GPU probe: pass --gres on the sbatch command line (no directive here).
# Used twice: `sbatch --test-only --gres=<candidate> ...` for syntax validation,
# and one real `sbatch --wait` run to confirm GPU allocation on a shard node.
#SBATCH --job-name=deskmcp-gres
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --mem=1G
#SBATCH --time=00:05:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.err
# NO --partition (Lua auto-routing).

set +x
umask 077
echo "job=$SLURM_JOB_ID node=$SLURM_NODELIST gres=${SLURM_GRES:-none}"
echo "cuda_visible_devices=${CUDA_VISIBLE_DEVICES:-UNSET}"
echo "job_gres_detail=$(scontrol show job "$SLURM_JOB_ID" 2>/dev/null | grep -oE 'TRES=[^ ]+|GRES=[^ ]+' | tr '\n' ' ')"
if command -v nvidia-smi >/dev/null 2>&1; then
  echo "nvidia_smi=$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null | tr '\n' ' ')"
else
  echo "nvidia_smi=MISSING"
fi
