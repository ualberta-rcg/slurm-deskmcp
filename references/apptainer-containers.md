# Apptainer / containerized desktop notes

Source: https://apptainer.org/docs/user/main/docker_and_oci.html and local
`/etc/subuid`, `/etc/subgid`, `/etc/apptainer/apptainer.conf` checks.

- `docker://` pulls build a cached SIF; `docker-daemon:`, `docker-archive:`,
  `Bootstrap: docker` also available.
- `--userns` / `-u` runs unprivileged in a user namespace; `--net`/`--ipc`/
  `--uts`/`--contain` isolate; `--compat` bundles `--containall --no-init
  --writable-tmpfs ...`; `--fakeroot` for fake root.
- **Dockerfile `USER` is ignored** and there is **no flag to override
  `ENTRYPOINT`** — use `apptainer exec`. Container-supplied init (tini/s6)
  conflicts with Apptainer's shim init under `--pid`/instances. SIF is read-only
  by default; `--writable-tmpfs` is the only always-safe parallel-write mode.
  Rootless Docker/Podman daemon access via `DOCKER_HOST`.

Local constraints: no `/etc/subuid`/`/etc/subgid` mapping for this user and no
fakeroot lines in `/etc/apptainer/apptainer.conf`, so `apptainer build
--fakeroot` from a `.def` is likely unavailable. `apptainer pull docker://...`
is rootless and works. `/cvmfs/containers.computecanada.ca` is empty on the
login node (compute-node state UNVERIFIED). Alliance CVMFS skill: `module load
apptainer; apptainer exec --nv image.sif ...`; CVMFS is visible inside
containers.

Plan: v1 needs no image build. If Phase 0 shows missing `xdotool`/`wmctrl`/
AT-SPI libs or Chrome CDP deps, pull a suitable image into
`$SCRATCH/agent-desktop/images/` (pin digest, record URL+digest+license in
`container/PULLS.md`), or stage checksum-verified binaries into
`$SLURM_TMPDIR`. If no upstream image fits, write a `.def` here but build it on
the P0 Linux build/services VM from
`/project/aip-rahimk/autonomous-manufacturing/INFRASTRUCTURE.md`, then copy the
SIF to `images/`. Avoid s6-overlay images (linuxserver webtop) — main porting
risk. XFCE + Xvfb + noVNC + Chrome + xdotool + AT-SPI can run rootless, but no
single verified image ships all of them.
