# Image pulls

No images pulled yet. When one is needed, record one row per pull:

| Date | SIF path | Source (docker://...) | Digest | License | Built/pulled on | Why |
|---|---|---|---|---|---|---|
| — | — | — | — | — | — | — |

Rules: pull inside a Slurm job with `module --force purge; module load
StdEnv/2026; module load apptainer/1.5.4` (the `StdEnv/2026` prerequisite was
found by Phase 0; verify versions via `module spider`), pin by digest, write to
`$SCRATCH/slurm-deskmcp/images/`,
copy to `images/` only if durable. Never pull s6/systemd-based webtop images
(Apptainer init conflict). No image is required for v1.
