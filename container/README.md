# Containers

v1 needs **no image build**. CVMFS modules supply the runtimes; if Phase 0 shows
missing `xdotool`/`wmctrl`/AT-SPI libs or Chrome CDP deps, prefer:

1. checksum-verified release binaries staged into `$SLURM_TMPDIR`; or
2. `apptainer pull docker://<image>` into `$SCRATCH/slurm-deskmcp/images/`
   (rootless, pin by digest, record in `PULLS.md`); or
3. stage wheels/tarballs over HTTPS through the whitelisted Squid proxy.

`desktop-tools.def` is a **written artifact for later**, to be built on the P0
Linux build/services VM described in
`/project/aip-rahimk/autonomous-manufacturing/INFRASTRUCTURE.md` (has root and
internet). There is no `/etc/subuid`/`/etc/subgid` mapping for this user, so
`apptainer build --fakeroot` from a `.def` is likely unavailable on Vulcan.

Running a SIF: `apptainer exec --nv -B $RUN_ROOT,$SCRATCH ...` with project
code bound read-only. Dockerfile `USER` is ignored, there is no `ENTRYPOINT`
override (use `apptainer exec`), s6/systemd init conflicts with Apptainer's
shim, SIF is read-only by default and only `--writable-tmpfs` is safe for
parallel writes. See `references/apptainer-containers.md`.
