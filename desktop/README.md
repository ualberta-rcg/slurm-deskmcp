# Desktop launchers

`launchers.sh` is a sourced bash library, not a job script. `jobs/launch-desktop.sh`
sources it after `jobs/env.sh` and owns the `DESKMCP_PIDS` cleanup trap.

| Function | Starts | Gate |
|---|---|---|
| `deskmcp_start_display` | `Xvfb :$DISP` 1440x900x24; optional loopback `Xvnc` + `websockify` | `xdpyinfo` |
| `deskmcp_start_xfce` | `dbus-launch`, `xfce4-session`, XDG-only config, Chrome helper desktop files | `kill -0` on session pid |
| `deskmcp_start_chrome <url>` | headful `google-chrome-stable` with loopback CDP | `GET /json/version` |
| `deskmcp_start_recording <mp4>` | `ffmpeg -f x11grab` at 2 fps | none; caller checks `ffprobe` frame count |

Lineage: trimmed from the read-only OOD template
`/var/www/ood/apps/templates/desktops/xfce.sh` (env cleanup, autostart
suppression, `helpers.rc` + `xdg-mime` Chrome defaulting, `--proxy-server`,
`env -u LD_PRELOAD`, `--no-sandbox --disable-gpu`). That template is never
modified and its `sudo create-ice.sh` step (`template/before.sh.erb`) is not
used: a plain Slurm job has no ICE requirement.

Deliberate differences:

- All XDG config/data/runtime dirs live under `$TMP=$SLURM_TMPDIR/adesk`, so
  **no job writes to `~/.config`** and two jobs cannot fight over panel config.
- `DESKMCP_ENABLE_VNC=1` gives an optional one-time random VNC password in a 0600
  file under `$RUN_ROOT`; only loopback listeners, never logged. Optional
  `websockify --heartbeat=30` mirrors OOD's `ood_core/vnc.rb` view-only path.
- Chrome CDP flags are **verified** on the compute image (jobs 2981435,
  2981634): `Chrome/157.0.8103.38`, `/json/version` and a real fixture page
  target, with a 60 s startup gate after a ~21 s cold start in the first probe.
  If CDP fails on another image, fall back to `import -window root` screenshots
  and the local HTML fixture's own state file.

Hardware input (`xdotool`/XTEST, `wmctrl`/EWMH, AT-SPI trees) is deliberately
**not** in this file: Phase 0 found those binaries missing on `compute1`. See
`mcp/` for the tool ladder that starts at CDP/DOM and treats raw clicks as the
fallback.
