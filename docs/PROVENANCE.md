# Provenance contract

Patterned on `/scratch/rahimk/repos/example-using-agenticai/naca-papers/PROCESS.md`
(per-run dirs keyed by job/task id, keep every failed run's log, job-id ->
outcome -> what-changed changelog, three independent validation bars), with
trace-shape cues from `open-telemetry/semantic-conventions-genai` and the OpenAI
Agents SDK's automatic MCP tracing.

## Bundle layout

`$SCRATCH/slurm-deskmcp/runs/<jobid>[_<array_task_id>]/`:

| File | Content |
|---|---|
| `events.jsonl` | Append-only, 0600: every `tools/call` with sanitized args, model, endpoint, step, latency, hashed observation, redaction decision. |
| `tools.json` | `tools/list` snapshot at startup. |
| `catalog.json` | Sanitized live Aleph `?all=true` catalog (no key material). |
| `session.mp4` / `screenshots/` | `ffmpeg -f x11grab` at 2 fps, or periodic `import -window root`. |
| `SUMMARY.md` | Task, model, steps, tool calls, elapsed, routes, final answer. |
| `environment.txt` | Named non-secret environment subset only — never an `env` dump. |
| `slurm.txt` | `scontrol --version`, `sacct`, `seff`. |
| `redaction_audit.json` | Sentinel/key-shaped-string scan of text artifacts. |
| `manifest.json` | Relative path -> bytes + sha256 of every file in the bundle. |

Every event carries `job_id`, `step`, `model`, `tool`, and `ts` — "every action
traces back to you". Observations are hashed rather than embedded, so screen
content and page text do not leak into the trace. The sidecar's own logs contain
only method and path, never headers or bodies.

## Recording

`ffmpeg -f x11grab -framerate 2 -video_size 1440x900 -i :$DISP.0 -c:v libx264
-preset ultrafast -pix_fmt yuv420p` inside the job, started by
`desktop/launchers.sh`. The EXIT trap sends SIGINT so the MP4 moov atom is
written, then `ffprobe -count_frames` reports the frame count. Frames stay on
`$SCRATCH`; they are hashed in `manifest.json` and never sent to an external
provider. Fallback: periodic `import -window root` screenshots.

## Redaction

`config/redaction.yml` supplies the rules: `umask 077`, 0600 logs,
`shell_xtrace: false`, window-title denylist, no `Authorization`/env dumps, no
`curl -v`, and `frames_to_external_provider: false`. `mcp/server.py` and
`mcp/client.py` both `scrub()` credential-shaped keys and key-shaped values
before dispatch, logging, or returning. The `DESKMCP_FAKE_TOKEN_...` sentinel in
`jobs/phase0.sbatch` and `mcp/client.py --self-test` asserts no key-shaped
string reaches stdout/probe/events. `agent/provenance.py` performs the final
text-artifact scan and emits `redaction_audit.json`.

## Retention

`$SCRATCH` is temporary and rotated out without warning — never keep the only
copy of important data there. Promote only small cleaned results (summaries,
checker results, changelog rows) into `/project/aip-rahimk/slurm-deskmcp`, then
commit them and push `main` — committing is the default workflow, with a
changelog row before each commit and a scoped PII/credential audit first.
Aggregate many small files into a tar before copying. A 4-way array aggregation
is an append-only manifest join, not a shared desktop or a shared state file.
