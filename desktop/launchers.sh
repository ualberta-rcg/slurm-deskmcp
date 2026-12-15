#!/bin/bash
# Sourced library: Xvfb/Xvnc, XFCE and headful Chrome launchers for an in-job
# agent desktop. Adapted (trimmed) from the read-only OOD template
# /var/www/ood/apps/templates/desktops/xfce.sh; we never edit that file.
#
# Differences from the OOD template that matter here:
#   * ALL config/data goes to XDG_* under $TMP (no writes to ~/.config).
#   * Chrome gets a loopback CDP port and a per-job profile.
#   * Functions only append PIDs to DESKMCP_PIDS; the caller owns the EXIT trap.
#   * No `sudo create-ice.sh`, no monitor.xml moves, no `wait` on the session.

deskmcp_log(){ printf '[deskmcp:%s] %s\n' "${1:-desktop}" "${*:2}"; }

deskmcp_start_display(){
  local disp=":$DISP"
  local i
  # Optional human viewing path (off by default). Xvnc IS an X server, so it
  # REPLACES Xvfb on the same display; starting both would collide.
  if [ "${DESKMCP_ENABLE_VNC:-0}" = "1" ]; then
    # All ports come from the node-local claim allocator; never modulo job ids.
    : "${VNC_PORT:?jobs/allocate.py must set VNC_PORT}"
    VNC_PASS_FILE="$RUN_ROOT/vnc.pass"; chmod 600 "$RUN_ROOT" 2>/dev/null || true
    # VNC DES auth uses at most 8 characters; keep the plaintext in a 0600 file.
    (umask 077; head -c 24 /dev/urandom | base64 | tr -d '/+=' | head -c 8 \
      > "$VNC_PASS_FILE"; printf '\n' >> "$VNC_PASS_FILE")
    export VNC_HOST=127.0.0.1
    local -a xvnc_args=(-geometry "${DESKMCP_GEOMETRY:-1440x900}" -depth 24
      -rfbport "$VNC_PORT" -localhost -nolisten tcp)
    if command -v vncpasswd >/dev/null; then
      # Xvnc's -PasswordFile is vncpasswd-obfuscated, not plaintext.
      (umask 077; vncpasswd -f < "$VNC_PASS_FILE" > "$TMP/vnc.obf")
      xvnc_args+=(-SecurityTypes VncAuth -PasswordFile "$TMP/vnc.obf")
      VNC_PASSWORD=$(cat "$VNC_PASS_FILE"); export VNC_PASSWORD
    else
      # No unauthenticated RFB, even on loopback: fail closed instead.
      deskmcp_log display "vncpasswd absent; refusing an unauthenticated Xvnc"
      return 1
    fi
    Xvnc "$disp" "${xvnc_args[@]}" > "$RUN_ROOT/xvnc.log" 2>&1 &
    DESKMCP_DISPLAY_PID=$!; export DESKMCP_DISPLAY_PID
    DESKMCP_PIDS+=("$DESKMCP_DISPLAY_PID")
    for i in $(seq 1 15); do
      xdpyinfo -display "$disp" >/dev/null 2>&1 && break
      sleep 1
    done
    xdpyinfo -display "$disp" >/dev/null 2>&1 || {
      deskmcp_log display "Xvnc failed; see $RUN_ROOT/xvnc.log"; return 1; }
    deskmcp_log display "Xvnc up on $disp (loopback rfb port $VNC_PORT, 0600 password file)"
    if [ "${DESKMCP_ENABLE_WEBSOCKIFY:-0}" = "1" ] && command -v websockify >/dev/null; then
      : "${WEB_PORT:?jobs/allocate.py must set WEB_PORT}"
      websockify --heartbeat=30 127.0.0.1:"$WEB_PORT" 127.0.0.1:"$VNC_PORT" \
        > "$RUN_ROOT/websockify.log" 2>&1 &
      DESKMCP_PIDS+=($!)
      deskmcp_log display "websockify on 127.0.0.1:$WEB_PORT (view-only client)"
    fi
    return 0
  fi
  Xvfb "$disp" -screen 0 "${DESKMCP_SCREEN:-1440x900x24}" -nolisten tcp \
    > "$RUN_ROOT/xvfb.log" 2>&1 &
  DESKMCP_DISPLAY_PID=$!; export DESKMCP_DISPLAY_PID
  DESKMCP_PIDS+=("$DESKMCP_DISPLAY_PID")
  for i in $(seq 1 15); do
    xdpyinfo -display "$disp" >/dev/null 2>&1 && break
    sleep 1
  done
  xdpyinfo -display "$disp" >/dev/null 2>&1 || {
    deskmcp_log display "Xvfb failed; see $RUN_ROOT/xvfb.log"; return 1; }
  deskmcp_log display "Xvfb up on $disp ($(xdpyinfo -display "$disp" | grep dimensions))"
}

deskmcp_start_xfce(){
  # env cleanup, same as the OOD template; jobs/env.sh already did most of it.
  unset DBUS_SESSION_BUS_ADDRESS DBUS_SESSION_BUS_PID XDG_SESSION_TYPE WAYLAND_DISPLAY
  unset $(env | grep -o '^BASH_FUNC_.*%%' | cut -d= -f1) 2>/dev/null || true
  export XDG_CURRENT_DESKTOP=XFCE
  export XDG_DATA_DIRS="$XDG_DATA_HOME:/usr/local/share:/usr/share"
  export PATH=/snap/bin:/usr/local/bin:/usr/bin:/usr/local/sbin:/usr/sbin:/sbin:/bin:$PATH

  mkdir -p "$XDG_CONFIG_HOME/xfce4/xfconf/xfce-perchannel-xml" \
           "$XDG_CONFIG_HOME/xfce4/terminal" "$XDG_CONFIG_HOME/autostart" \
           "$XDG_DATA_HOME/applications" "$XDG_DATA_HOME/xfce4/helpers" \
           "$XDG_RUNTIME_DIR"
  chmod 700 "$XDG_RUNTIME_DIR"

  # Default panel config avoids the first-run GUI prompt; source file is system
  # read-only and may be absent on some images.
  local panel="$XDG_CONFIG_HOME/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml"
  [ -f "$panel" ] || cp /etc/xdg/xfce4/panel/default.xml "$panel" 2>/dev/null || true

  # Suppress noisy/unavailable autostart apps INSIDE the job's config dir.
  local app
  for app in polkit-gnome-authentication-agent-1 nm-applet blueman light-locker \
             xscreensaver xfce4-power-manager xfce-polkit gnome-keyring-daemon \
             pulseaudio tracker-extract tracker-miner-fs-3 update-notifier; do
    printf '[Desktop Entry]\nType=Application\nName=%s\nExec=%s\nHidden=true\n' \
      "$app" "$app" > "$XDG_CONFIG_HOME/autostart/$app.desktop"
  done

  # XFCE's exo-open reads helpers.rc only (not mimeapps.list), and the CVMFS
  # default is firefox, which is absent on compute images.
  printf 'WebBrowser=google-chrome\nTerminalEmulator=xfce4-terminal\n' \
    > "$XDG_CONFIG_HOME/xfce4/helpers.rc"
  command -v xdg-mime >/dev/null 2>&1 && xdg-mime default google-chrome.desktop \
    text/html x-scheme-handler/http x-scheme-handler/https application/pdf \
    >/dev/null 2>&1 || true

  local chrome_bin=/usr/bin/google-chrome-stable
  local chrome_src=/usr/share/applications/google-chrome.desktop
  local proxy="${https_proxy:-${http_proxy:-}}"
  local exec_line="env -u LD_PRELOAD $chrome_bin --no-sandbox --disable-gpu-sandbox --disable-gpu --password-store=basic --use-mock-keychain"
  [ -n "$proxy" ] && exec_line="$exec_line --proxy-server=$proxy"
  if [ -x "$chrome_bin" ] && [ -f "$chrome_src" ]; then
    sed -e "s#^Exec=$chrome_bin#Exec=$exec_line#" "$chrome_src" \
      > "$XDG_DATA_HOME/applications/google-chrome.desktop"
  fi
  local hcmd="env -u LD_PRELOAD %B --no-sandbox --disable-gpu-sandbox --disable-gpu --password-store=basic --use-mock-keychain"
  [ -n "$proxy" ] && hcmd="$hcmd --proxy-server=$proxy"
  cat > "$XDG_DATA_HOME/xfce4/helpers/google-chrome.desktop" <<EOF
[Desktop Entry]
Version=1.0
Type=X-XFCE-Helper
Name=Google Chrome
StartupNotify=true
X-XFCE-Binaries=google-chrome-stable;google-chrome;
X-XFCE-Category=WebBrowser
X-XFCE-Commands=$hcmd;
X-XFCE-CommandsWithParameter=$hcmd "%s";
EOF
  grep -q '^CommandLoginShell=' "$XDG_CONFIG_HOME/xfce4/terminal/terminalrc" 2>/dev/null \
    && true || echo 'CommandLoginShell=TRUE' >> "$XDG_CONFIG_HOME/xfce4/terminal/terminalrc"

  eval "$(dbus-launch --sh-syntax)" 2>/dev/null || true
  export DBUS_SESSION_BUS_ADDRESS DBUS_SESSION_BUS_PID
  [ -n "${DBUS_SESSION_BUS_PID:-}" ] && DESKMCP_PIDS+=("$DBUS_SESSION_BUS_PID")
  xfconf-query -c xfce4-session -p /startup/ssh-agent/enabled -n -t bool -s false \
    >/dev/null 2>&1 || true
  xfconf-query -c xfce4-session -p /startup/gpg-agent/enabled -n -t bool -s false \
    >/dev/null 2>&1 || true

  xfce4-session > "$RUN_ROOT/xfce.log" 2>&1 &
  DESKMCP_XFCE_PID=$!
  DESKMCP_PIDS+=("$DESKMCP_XFCE_PID")
  sleep 3
  kill -0 "$DESKMCP_XFCE_PID" 2>/dev/null || {
    deskmcp_log xfce "xfce4-session failed; see $RUN_ROOT/xfce.log"; return 1; }
  # Phase 0.5: no _NET_SUPPORTING_WM_CHECK was set -> explicitly start xfwm4.
  if command -v xfwm4 >/dev/null 2>&1 && \
     ! xprop -display ":$DISP" -root _NET_SUPPORTING_WM_CHECK 2>/dev/null | grep -q 'window id'; then
    xfwm4 --display ":$DISP" > "$RUN_ROOT/xfwm4.log" 2>&1 &
    DESKMCP_PIDS+=($!)
    sleep 2
  fi
  deskmcp_log xfce "session up (pid $DESKMCP_XFCE_PID, config in $XDG_CONFIG_HOME)"
}

deskmcp_start_chrome(){
  local url="${1:-about:blank}"
  : "${CDP_PORT:?jobs/allocate.py must set CDP_PORT}"
  local proxy="${https_proxy:-${http_proxy:-}}"
  mkdir -p "$TMP/chrome"
  local -a args=(--no-sandbox --disable-gpu-sandbox --disable-gpu
    --password-store=basic --use-mock-keychain
    --disable-dev-shm-usage --no-first-run --no-default-browser-check
    --disable-extensions --remote-debugging-address=127.0.0.1
    --remote-debugging-port="$CDP_PORT" --user-data-dir="$TMP/chrome"
    --window-size=1280,800 --proxy-bypass-list='127.0.0.1;localhost')
  [ -n "$proxy" ] && args+=(--proxy-server="$proxy")
  env -u LD_PRELOAD google-chrome-stable "${args[@]}" "$url" \
    > "$RUN_ROOT/chrome.log" 2>&1 &
  DESKMCP_CHROME_PID=$!
  DESKMCP_PIDS+=("$DESKMCP_CHROME_PID")
  local i
  # Chrome needed ~21 s to bring up DevTools in Phase 0.5 (dbus noise).
  for i in $(seq 1 60); do
    curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$CDP_PORT/json/version" && break
    sleep 1
  done
  curl -s -o /dev/null --max-time 3 "http://127.0.0.1:$CDP_PORT/json/version" || {
    deskmcp_log chrome "CDP did not come up; see $RUN_ROOT/chrome.log"; return 1; }
  deskmcp_log chrome "headful Chrome + CDP on 127.0.0.1:$CDP_PORT"
}

deskmcp_start_recording(){
  local out="${1:-$RUN_ROOT/session.mp4}"
  if [ "${DESKMCP_RECORDING:-x11grab}" = "x11grab" ] && command -v ffmpeg >/dev/null; then
    ffmpeg -hide_banner -loglevel error -y -f x11grab -framerate 2 \
      -video_size "${DESKMCP_VIDEO_SIZE:-1440x900}" -i ":$DISP.0" \
      -c:v libx264 -preset ultrafast -pix_fmt yuv420p "$out" \
      > "$RUN_ROOT/ffmpeg.log" 2>&1 &
    DESKMCP_FFMPEG_PID=$!
    DESKMCP_PIDS+=("$DESKMCP_FFMPEG_PID")
    deskmcp_log recording "ffmpeg x11grab -> $out (pid $DESKMCP_FFMPEG_PID)"
  else
    deskmcp_log recording "x11grab unavailable/disabled; use periodic import screenshots"
  fi
}
