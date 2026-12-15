#!/bin/bash
# Short in-job diagnostic for the CVMFS scipy-stack/matplotlib failure in
# 2985971 and 2986135. No display, no credentials, no heavy work.
#   sbatch jobs/app_diag.sbatch
#SBATCH --job-name=deskmcp-app-diag
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=2G
#SBATCH --time=00:10:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only).

source /project/aip-rahimk/slurm-deskmcp/jobs/env.sh
set +x
umask 077
R=$DESKMCP_ROOT

module --force purge >/dev/null 2>&1 || true
for m in StdEnv/2026 python/3.14.7 scipy-stack/2026b gnuplot/6.0.3 ffmpeg/9.0.2; do
  module load "$m" >/dev/null 2>&1 || echo "DIAG_MODULE_LOAD_FAILED $m"
done
echo "DIAG_PYTHON=$(command -v python3)"
echo "DIAG_PYTHONPATH=${PYTHONPATH:-unset}"
python3 -B -c 'import sys; print("DIAG_VERSION", sys.version.split()[0]); [print("DIAG_SYSPATH", p) for p in sys.path]'
echo "=== module show (paths only) ==="
module show scipy-stack/2026b 2>&1 | grep -Ei 'pythonpath|prepend_path|append_path|setenv' | head -30
echo "=== import check ==="
python3 -B -c 'import matplotlib; print("DIAG_MPL", matplotlib.__version__, matplotlib.__file__)' 2>&1 | head -12
python3 -B -c 'import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt; import numpy as np; x=np.linspace(0,6.28,200); plt.plot(x,np.sin(x)); plt.savefig("'"$RUN_ROOT"'/diag_plot.png",dpi=90); print("DIAG_PLOT=ok")' 2>&1 | head -12
echo "APP_DIAG=done bundle=$RUN_ROOT"
