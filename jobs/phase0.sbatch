#!/bin/bash
# Phase 0 -- read-only environment verification on a COMPUTE node.
# No Python/compiles/installs on the login node; everything here runs in a job.
#SBATCH --job-name=deskmcp-p0
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=4G
#SBATCH --time=00:15:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.err
# NO --partition (Lua auto-routing). NO --gres (CPU-only probe).

source /project/aip-rahimk/slurm-deskmcp/jobs/env.sh

PROBE=$RUN_ROOT/probe.txt
: > "$PROBE"; chmod 600 "$PROBE"
p(){ printf '%s\n' "$*" >> "$PROBE"; }

# Sentinel: a fake token in the environment. If it appears in the probe output
# or the job log, an env/header dump leaked. Never print matching lines.
SENTINEL="ADESK_FAKE_TOKEN_7f3c91e0b4a"
export DESKMCP_FAKE_TOKEN="$SENTINEL"

p "=== phase0 probe: job=$SLURM_JOB_ID node=$SLURM_NODELIST date=$(date -Is) ==="
p "slurm_version=$(scontrol --version 2>&1)"
p "tmpdir=$SLURM_TMPDIR tmpdir_writable=$(test -w "$SLURM_TMPDIR" && echo yes || echo no)"
p "scratch=${SCRATCH:-UNSET} run_root=$RUN_ROOT"
p "proxy=${https_proxy:-UNSET} no_proxy=$no_proxy"
p "xdg_cache_home=$XDG_CACHE_HOME"

p "--- binaries ---"
for b in Xvfb Xvnc vncserver websockify xfce4-session dbus-launch xdpyinfo xrandr \
         xprop xdotool wmctrl import ffmpeg ffprobe python3 git curl jq xclip xterm \
         google-chrome-stable chromium chromium-browser chromium-browser-stable \
         x11vnc scrot xwd computer-use-linux apptainer; do
  p "$(printf '%-24s %s' "$b" "$(command -v "$b" 2>/dev/null || echo MISSING)")"
done

p "--- libraries ---"
ldconfig -p 2>/dev/null | grep -Ei 'atspi|Xtst|libX11|libpng|libjpeg' | head -20 >> "$PROBE" || true
p "--- python modules (in-job only) ---"
python3 -I -c 'import importlib.util as u; print("pyatspi:",bool(u.find_spec("pyatspi")),"gi:",bool(u.find_spec("gi")),"mcp:",bool(u.find_spec("mcp")),"PIL:",bool(u.find_spec("PIL")))' >> "$PROBE" 2>&1 || true

p "--- modules (module spider, never guessed) ---"
for m in apptainer nodejs rust python ffmpeg scipy-stack; do
  p "$m: $(module spider "$m" 2>&1 | grep -E '^  *[A-Za-z0-9_-]+/[0-9]' | tr '\n' ' ')"
done

p "--- Xvfb + xdpyinfo gate ---"
Xvfb ":$DISP" -screen 0 1440x900x24 -nolisten tcp > "$RUN_ROOT/xvfb.log" 2>&1 &
XVFB_PID=$!
trap 'kill "$XVFB_PID" 2>/dev/null || true' EXIT
sleep 1
for i in 1 2 3 4 5; do xdpyinfo -display ":$DISP" >/dev/null 2>&1 && break; done
p "xvfb_pid=$XVFB_PID xdpyinfo=$(xdpyinfo -display ":$DISP" >/dev/null 2>&1 && echo yes || echo no)"
xdpyinfo -display ":$DISP" 2>/dev/null | grep -E 'dimensions|depth of root' >> "$PROBE" || true

p "--- apptainer / CVMFS containers ---"
p "apptainer_version=$(module --force purge >/dev/null 2>&1 && module load StdEnv/2026 >/dev/null 2>&1 && module load apptainer/1.5.4 >/dev/null 2>&1 && apptainer --version 2>&1 || echo 'load-or-version-failed')"
p "stdenv_2026=$(module --force purge >/dev/null 2>&1 && module load StdEnv/2026 >/dev/null 2>&1 && echo yes || echo no)"
p "cvmfs_containers_dir=$(test -d /cvmfs/containers.computecanada.ca && echo yes || echo no)"
p "cvmfs_containers_count=$(ls -1 /cvmfs/containers.computecanada.ca 2>/dev/null | wc -l)"

p "--- GRES / node detail ---"
scontrol show node "$SLURM_NODELIST" 2>/dev/null | grep -E 'Gres=|CfgTRES=' >> "$PROBE" || true
p "sinfo_gres=$(sinfo -h -o '%G' --Node | sort -u | tr '\n' ' ')"

p "--- Aleph reachability (HTTP status only, NO key, NO header dumps) ---"
GW_URL=${GW_URL:-https://inference.vulcan.alliancecan.ca}
for url in "$GW_URL/v1/models?all=true" "$GW_URL/anthropic/v1/models" "$GW_URL/v1/models" https://example.com; do
  p "http_status $url = $(curl -s -o /dev/null -w '%{http_code}' --max-time 30 "$url" 2>/dev/null || echo blocked)"
done
p "aleph_keyfile_readable=$(test -r "$HOME/.aleph_tyk.env" && echo yes || echo no)"   # contents NEVER read

p "--- docs RAG reachability (status only) ---"
p "docs_api_status=$(curl -s -o /dev/null -w '%{http_code}' --max-time 30 -X POST https://docs-api.vulcan.alliancecan.ca/query -H 'Content-Type: application/json' -d '{"question":"Slurm job time limits","top_n":1}' 2>/dev/null || echo blocked)"

cat "$PROBE"
LOG=/scratch/rahimk/slurm-deskmcp/logs/${SLURM_JOB_NAME}_${SLURM_JOB_ID}.out
[ -f "$LOG" ] || { echo "REDACTION_SELF_TEST=LEAK"; status=1; }
if grep -q "$SENTINEL" "$PROBE" || grep -q "$SENTINEL" "$LOG" 2>/dev/null; then
  echo "REDACTION_SELF_TEST=LEAK"
else
  echo "REDACTION_SELF_TEST=CLEAN"
fi
