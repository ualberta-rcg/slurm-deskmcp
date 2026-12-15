Run artifacts do **not** live here. Every job writes to:

```
$SCRATCH/slurm-deskmcp/runs/<jobid>[_<array_task_id>]/
```

`$SCRATCH` is temporary and unbacked-up; only small cleaned results (eval
scoreboards, `SUMMARY.md`, changelog entries) are promoted into `evals/results/`
or `docs/CHANGELOG.md`, following the PROCESS.md contract. Screen recordings,
frames and full traces stay in `$SCRATCH` (aggregated into one tar if kept).
