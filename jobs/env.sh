#!/bin/bash
# Shared in-job environment. Source it; never execute on the login node.
# No credentials are read here -- the harness supplies TYK_KEY at runtime when
# a provider adapter actually needs it. Displays, ports and caches come from
# the node-local claim allocator in jobs/allocate.py, never from modulo math.

set +x
umask 077

export ADESK_ROOT=/project/aip-rahimk/agent-desktop-ood
export ADESK_SCRATCH=${SCRATCH:-/scratch/rahimk}/agent-desktop
export RUN_ROOT=$ADESK_SCRATCH/runs/${SLURM_JOB_ID}${SLURM_ARRAY_TASK_ID:+_$SLURM_ARRAY_TASK_ID}
mkdir -p "$RUN_ROOT" "$ADESK_SCRATCH"/{logs,runs,cache,hf_cache}

# O_CREAT|O_EXCL claims under node-local /tmp, OS-assigned loopback ports held
# while allocation.json is written. Fails closed rather than sharing a resource.
# `exit` (not `return`) is deliberate: when env.sh is sourced, a `return` would
# only leave the sourced file and the job would continue with no allocation.
python3 -I -B "$ADESK_ROOT/jobs/allocate.py" --run-root "$RUN_ROOT" \
  --emit "$RUN_ROOT/allocation.env" || exit 1
source "$RUN_ROOT/allocation.env"

export TMP=${TMP:-$SLURM_TMPDIR/adesk_${SLURM_JOB_ID}_$ADESK_ALLOC_ID}
export XDG_CACHE_HOME=${XDG_CACHE_HOME:-$ADESK_SCRATCH/cache/${SLURM_JOB_ID}_$ADESK_ALLOC_ID}
export HF_HOME=${HF_HOME:-$ADESK_SCRATCH/hf_cache/${SLURM_JOB_ID}_$ADESK_ALLOC_ID}
export XDG_RUNTIME_DIR=$TMP/xdg-runtime
export XDG_CONFIG_HOME=$TMP/xdg-config
export XDG_DATA_HOME=$TMP/xdg-data
export MPLCONFIGDIR=$TMP/mplconfig

mkdir -p "$TMP" "$XDG_RUNTIME_DIR" "$XDG_CONFIG_HOME" "$XDG_DATA_HOME" \
         "$XDG_CACHE_HOME" "$HF_HOME" "$MPLCONFIGDIR"
chmod 700 "$XDG_RUNTIME_DIR"

# XFCE config lives under $XDG_CONFIG_HOME -- never ~/.config.
unset DBUS_SESSION_BUS_ADDRESS DBUS_SESSION_BUS_PID XDG_SESSION_TYPE WAYLAND_DISPLAY
unset $(env | grep -o '^BASH_FUNC_.*%%' | cut -d= -f1) 2>/dev/null || true
export PATH=/snap/bin:/usr/local/bin:/usr/bin:/usr/local/sbin:/usr/sbin:/sbin:/bin:$PATH
export no_proxy=127.0.0.1,localhost
export DISPLAY=:$DISP
