# Existing Vulcan OOD desktop substrate (read-only)

10 apps use `template: "vnc"` (afni, blender, desktop_expert, fsl, matlab,
mrtrix, octave, paraview, qgis, vmd). `desktop_expert` is the pure-desktop one.

- `submit.yml.erb`: `batch_connect: template: "vnc"`, `websockify_cmd` from
  CVMFS gentoo/2023; native `-N 1 -n num_cores --time=<hours>:00:00`; optional
  `--gres=gpu:<type>:<count>` and `--mem=<G>G`.
- `template/script.sh.erb`: `xhost +SI:localuser:$USER`, ERB-inlines
  `/var/www/ood/apps/templates/desktops/#{context.desktop}.sh`.
- `template/before.sh.erb`: `sudo /usr/local/bin/create-ice.sh "$(id -u)"`,
  `XDG_RUNTIME_DIR=/tmp/xdg-runtime-$(id -u)`, VirtualGL with
  `libvglfaker-nodl.so` + `VGL_DISPLAY=egl`, else `LIBGL_ALWAYS_SOFTWARE=1`.
- `form.yml.erb`: title "Interactive Desktop", `min_cores=8`, `min_mem_gb=16`,
  gnome/mate/xfce, imports `job_params` and `form_params_env`, hidden
  `memtask_checkbox: "1"`.
- `/var/www/ood/apps/templates/job_params`: `bc_num_hours` max 8 —
  "Maximum walltime for interactive sessions is 8 hours".
- `desktops/xfce.sh`: full XFCE launcher — env cleanup, monitors.xml,
  panel defaults, `dbus-launch`, autostart noise suppression, Chrome `.desktop`
  patch (`env -u LD_PRELOAD ... --no-sandbox --disable-gpu-sandbox --disable-gpu`
  + `--proxy-server`), `helpers.rc` `WebBrowser=google-chrome`, `xdg-mime`,
  user XFCE helper desktop, `xfce4-session &`, `OOD_APP_LAUNCH` module load and
  `wait`.
- `paice_gpu_info.rb`: `gpu_sharing_available false`, `slices_per_gpu nil`,
  `softmig_slices=4 effective_tier=4 gres_has_shard=1` -> OOD forms cannot
  request GPU shards even though Slurm exposes `shard:l40s:16`.

`ood_core/vnc.rb` (OSC 4.2.0) handles TurboVNC/Xvnc, one-time VNC passwords,
view-only `spassword`, `connection.yml`, websockify `--heartbeat=30`, noVNC
1.3.0, password in the URL fragment. **No documented co-control/takeover
primitive.** Never include `view.html.erb` for VNC apps.

Conclusion: reuse the launcher *logic* by copying/trimming into `desktop/`, but
run it as a plain Slurm job. An OOD "AI Desktop" app (dev mode, copying
`desktop_expert`) is a v2 human-viewer adapter; OOD dev mode is likely not
enabled here.
