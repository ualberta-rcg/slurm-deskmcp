#!/bin/bash
# Phase 0.5 -- desktop smoke on a COMPUTE node. No installs, no system changes.
# Proves: Xvfb + dbus + XFCE + headful Chrome/CDP + loopback fixture + x11grab.
#SBATCH --job-name=deskmcp-p05
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=8G
#SBATCH --time=00:20:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.err
# NO --partition (Lua auto-routing). CPU-only: no GRES in this job.

source /project/aip-rahimk/slurm-deskmcp/jobs/env.sh

P=$RUN_ROOT/smoke.txt
: > "$P"; chmod 600 "$P"
p(){ printf '%s\n' "$*" >> "$P"; }
PIDS=()
cleanup(){
  for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
  sleep 1
  for pid in "${PIDS[@]}"; do kill -9 "$pid" 2>/dev/null || true; done
  python3 -I -B "$DESKMCP_ROOT/jobs/allocate.py" --run-root "$RUN_ROOT" --release || true
}
trap cleanup EXIT

# All ports are allocator-claimed; no job-id modulo derivations.
FIXTURE_PORT=$DESKMCP_FIXTURE_PORT
p "=== phase0.5 smoke: job=$SLURM_JOB_ID node=$SLURM_NODELIST date=$(date -Is) ==="
p "display=:$DISP cdp_port=$CDP_PORT fixture_port=$FIXTURE_PORT mcp_port=$MCP_PORT"
p "run_root=$RUN_ROOT tmp=$TMP xdg_config_home=$XDG_CONFIG_HOME"
p "home_config_before=$(stat -c '%Y %F' "$HOME/.config" 2>/dev/null || echo none)"

p "--- modules (StdEnv/2026 prerequisite for apptainer/1.5.4) ---"
p "apptainer_version=$(module --force purge >/dev/null 2>&1 && module load StdEnv/2026 >/dev/null 2>&1 && module load apptainer/1.5.4 >/dev/null 2>&1 && apptainer --version 2>&1 || echo 'load-or-version-failed')"
p "docs_api_status=$(curl -s -o /dev/null -w '%{http_code}' --max-time 30 -X POST https://docs-api.vulcan.alliancecan.ca/query -H 'Content-Type: application/json' -d '{"question":"Slurm job time limits","top_n":1}' 2>/dev/null || echo blocked)"

p "--- AT-SPI typelib / computer-use-linux ---"
p "atspi_typelib=$(find /usr/lib /usr/lib64 -name 'Atspi-2.0.typelib' -print -quit 2>/dev/null || echo MISSING)"
p "computer_use_linux=$(command -v computer-use-linux 2>/dev/null || echo MISSING)"
if command -v computer-use-linux >/dev/null 2>&1; then
  p "cul_doctor_readiness=$(computer-use-linux doctor 2>/dev/null | jq -c .readiness 2>/dev/null || echo 'doctor-failed')"
fi

p "--- local HTML fixture (loopback only) ---"
mkdir -p "$TMP/fixtures"
cat > "$TMP/fixtures/index.html" <<'HTML'
<!doctype html><html><head><title>adesk smoke fixture</title></head>
<body><h1 id="title">adesk fixture ready</h1>
<input id="name" type="text" placeholder="type here">
<button id="go" onclick="document.getElementById('out').textContent='clicked:'+document.getElementById('name').value">Go</button>
<p id="out">no result</p></body></html>
HTML
python3 -m http.server "$FIXTURE_PORT" --bind 127.0.0.1 --directory "$TMP/fixtures" > "$RUN_ROOT/fixture.log" 2>&1 &
PIDS+=($!)
for i in 1 2 3 4 5 6 7 8 9 10; do
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$FIXTURE_PORT/" && break
  sleep 1
done
p "fixture_http=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://127.0.0.1:$FIXTURE_PORT/" 2>/dev/null || echo blocked)"
p "fixture_title=$(curl -s --max-time 5 "http://127.0.0.1:$FIXTURE_PORT/" 2>/dev/null | grep -o '<title>[^<]*</title>' || echo none)"

p "--- Xvfb + dbus + XFCE ---"
Xvfb ":$DISP" -screen 0 1440x900x24 -nolisten tcp > "$RUN_ROOT/xvfb.log" 2>&1 &
PIDS+=($!)
for i in 1 2 3 4 5 6 7 8 9 10; do xdpyinfo -display ":$DISP" >/dev/null 2>&1 && break; sleep 1; done
p "xdpyinfo=$(xdpyinfo -display ":$DISP" >/dev/null 2>&1 && echo yes || echo no)"
p "screen=$(xdpyinfo -display ":$DISP" 2>/dev/null | grep dimensions || echo none)"
eval "$(dbus-launch --sh-syntax)" 2>/dev/null || true
p "dbus_pid=${DBUS_SESSION_BUS_PID:-none}"
[ -n "${DBUS_SESSION_BUS_PID:-}" ] && PIDS+=("$DBUS_SESSION_BUS_PID")
xfce4-session > "$RUN_ROOT/xfce.log" 2>&1 &
XFCE_PID=$!
PIDS+=("$XFCE_PID")
sleep 3
p "xfce_running=$(kill -0 "$XFCE_PID" 2>/dev/null && echo yes || echo no)"
# xfce4-session normally starts xfwm4; start it explicitly if no EWMH WM is up.
p "xfwm4=$(command -v xfwm4 2>/dev/null || echo MISSING)"
if command -v xfwm4 >/dev/null 2>&1; then
  xfwm4 --display ":$DISP" > "$RUN_ROOT/xfwm4.log" 2>&1 &
  PIDS+=($!)
  sleep 2
fi
p "xprop_root=$(xprop -display ":$DISP" -root _NET_SUPPORTING_WM_CHECK 2>/dev/null | head -1 || echo none)"

p "--- headful Chrome + CDP ---"
CHROME_LOG=$RUN_ROOT/chrome.log
env -u LD_PRELOAD google-chrome-stable \
  --no-sandbox --disable-gpu-sandbox --disable-gpu --disable-dev-shm-usage \
  --no-first-run --no-default-browser-check --disable-extensions \
  --remote-debugging-address=127.0.0.1 --remote-debugging-port="$CDP_PORT" \
  --user-data-dir="$TMP/chrome" --window-size=1280,800 \
  --proxy-server="${https_proxy:-}" --proxy-bypass-list='127.0.0.1;localhost' \
  "http://127.0.0.1:$FIXTURE_PORT/" > "$CHROME_LOG" 2>&1 &
PIDS+=($!)
CDP_T0=$(date +%s)
for i in $(seq 1 60); do
  curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$CDP_PORT/json/version" && break
  sleep 1
done
p "cdp_wait_seconds=$(( $(date +%s) - CDP_T0 ))"
p "cdp_version=$(curl -s --max-time 5 "http://127.0.0.1:$CDP_PORT/json/version" 2>/dev/null | jq -c '{Browser,webSocketDebuggerUrl}' 2>/dev/null || echo 'cdp-failed')"
p "cdp_targets=$(curl -s --max-time 5 "http://127.0.0.1:$CDP_PORT/json/list" 2>/dev/null | jq -c '[.[] | {type,title,url}]' 2>/dev/null || echo 'cdp-failed')"

p "--- screenshot + 5 s x11grab ---"
import -display ":$DISP" -window root "$RUN_ROOT/screenshot.png" 2>>"$RUN_ROOT/screenshot.log" || true
p "screenshot=$(test -s "$RUN_ROOT/screenshot.png" && stat -c '%s bytes' "$RUN_ROOT/screenshot.png" || echo FAILED)"
timeout 25 ffmpeg -hide_banner -loglevel error -y -f x11grab -framerate 2 \
  -video_size 1440x900 -i ":$DISP.0" -t 5 -c:v libx264 -preset ultrafast \
  -pix_fmt yuv420p "$RUN_ROOT/session.mp4" > "$RUN_ROOT/ffmpeg.log" 2>&1 || true
p "frames=$(ffprobe -v error -select_streams v:0 -count_frames -show_entries stream=nb_read_frames -of csv=p=0 "$RUN_ROOT/session.mp4" 2>/dev/null || echo FAILED)"
p "mp4_bytes=$(stat -c %s "$RUN_ROOT/session.mp4" 2>/dev/null || echo 0)"
p "ffmpeg_log=$(tr '\n' ' ' < "$RUN_ROOT/ffmpeg.log" 2>/dev/null | head -c 400)"

p "--- isolation / hygiene ---"
p "home_config_after=$(stat -c '%Y %F' "$HOME/.config" 2>/dev/null || echo none)"
p "xdg_config_files=$(find "$XDG_CONFIG_HOME" -type f 2>/dev/null | wc -l)"
p "chrome_profile_files=$(find "$TMP/chrome" -type f 2>/dev/null | wc -l)"
p "loopback_listeners=$(ss -ltn 2>/dev/null | grep -c ":$CDP_PORT\|:$FIXTURE_PORT" || echo 0)"

cat "$P"
