# Architecture (v2)

```
        Slurm job (one cgroup, one walltime, one allocated X display)
  ┌────────────────────────────────────────────────────────────────────────┐
  │ jobs/env.sh -> jobs/allocate.py (O_EXCL claims in /tmp/deskmcp_claims,    │
  │                OS-assigned 127.0.0.1 ports, per-run TMP/XDG/HF)        │
  │ Xvfb :$DISP -> dbus-launch -> xfce4-session -> headful Chrome/CDP       │
  │                                                                        │
  │ mcp/registry.py: 41 tools, capability groups                            │
  │   core, xtest (ctypes libX11/libXtst: mouse, keyboard, chords, batch,   │
  │     windows, desktop.activate), cdp (browser.* DOM snapshot-with-refs), │
  │   images (capture/scale/crop, coordinate mapping, SoM, bounded content),│
  │   a11y (AT-SPI tree), apps (allowlisted app.list/launch/state)          │
  │   slurm.*, router.*, alliance_docs_query (read-only / redacted views)   │
  │ Transports: loopback HTTP /mcp, JSON-RPC stdio, node-local Unix socket  │
  │                                                                        │
  │ agent/loop.py <-> config/providers.json + runtime env overrides         │
  │                  router/providers.py (names only, redacted_view)        │
  │                  router/adapters/{openai_compat,anthropic_compat}.py    │
  │                  router/router.py (role rules + weighted cost split)    │
  │                  router/catalog.py (Aleph always-up models)             │
  │                  cost.json / events.jsonl (semconv attributes)          │
  │                  external_providers.yml (Claude frontier still off)     │
  │                                                                        │
  │ provenance: ffmpeg x11grab, tools.json, capabilities.json, catalog.json,│
  │             cost.json, events.jsonl, manifest.json, SUMMARY.md          │
  └────────────────────────────────────────────────────────────────────────┘
              │ writes                          │ small cleaned results
              v                                v
   $SCRATCH/slurm-deskmcp/runs/<jobid>   /project/aip-rahimk/slurm-deskmcp
```

## Decisions

1. **Plain Slurm job, not OOD.** OOD's `desktop_expert` VNC app is capped at 8 h,
   cannot request GPU shards, needs a `sudo create-ice.sh` step, and has no
   documented co-control primitive. A job gets 3h–7d tiers, fractional GPU
   shards, and a cgroup/walltime blast-radius cap. OOD is an optional human
   viewing/takeover layer (`docs/OPTIONAL-OOD.md`); nothing under `/var/www/ood`
   or `/etc/ood` is modified.
2. **Loopback / node-local only.** The agent loop runs *inside* the job. Another
   AI attaches through `srun`-launched stdio or the per-job 0600 Unix socket
   under `$SLURM_TMPDIR` (`docs/INTER_AGENT.md`), with `tools.json` +
   `capabilities.json` as the advertised schema. No cluster-network listener.
3. **CVMFS runtimes, stdlib control, no image build.** `module spider`-verified
   versions supply Python/scipy-stack/gnuplot/ffmpeg. `mcp/x11.py` binds
   `libX11.so.6`/`libXtst.so.6` with ctypes, `mcp/a11y.py` uses the Atspi
   typelib, and `mcp/cdp.py` is a stdlib RFC6455 WebSocket client. Pinned
   clones are staged into `$SLURM_TMPDIR` as optional sidecars
   (`jobs/sidecars.sbatch`); when they cannot be built behind Squid, the stdlib
   fallback is authoritative, not a placeholder.
4. **MCP is the contract.** `mcp/registry.py` owns `TOOL_SPECS` and dispatch for
   all three transports; the ood-api rule applies — disabled capability groups
   are absent from `tools/list` rather than listed-and-refused, unknown names
   fail closed, and `DENIED_TOOLS` remains denied. Each swarm worker gets its
   own job, display, ports, caches, Chrome profile and MCP endpoint.
5. **Collision-proof allocation.** Displays and 14 loopback ports are claimed
   atomically, held by an open socket while `allocation.json` is written, and
   released by own-token only. `jobs/verify_claims.py` gates liveness
   (`xdpyinfo`, `/json/version`, `/health`) with job id, PID, X-lock PID and
   `/health` token echoes; `evals/isolation_check.py` joins concurrent bundles.
   No modulo-job-id derivations remain.
6. **Tool ladder**: script/CLI -> MCP/connectors -> CDP/DOM + AT-SPI -> on-cluster
   vision or local VLM on a shard -> raw pixels. Raw clicks are the fallback.
   `DESKMCP_SOM=1` toggles Set-of-Marks per provider because SoM is model-dependent.
7. **Runtime-configurable multi-model routing.** `config/providers.json` plus
   `DESKMCP_PROVIDER_<ID>_*` / `DESKMCP_ROLE_<ROLE>_MODEL` / `DESKMCP_COST_SPLIT`
   env overrides; `api_key_env` and `base_url_env` hold names, never values.
   `openai_compat` (`/v1/chat/completions`) and `anthropic_compat`
   (`/v1/messages`) stay separate adapters. Roles rotate through live routes
   (weighted round-robin) so cost actually splits across always-up Aleph
   models; the Claude frontier gate stays off. External calls are limited to
   public task text and counted; screen-derived content never leaves the cluster.

## Launch order

`jobs/env.sh` -> `jobs/allocate.py` -> `jobs/verify_claims.py` ownership gate
after the X server starts, and again with `--health` once the fixture and MCP
services echo the claim token -> `--release` in the EXIT trap.

`jobs/launch-desktop.sh` (verified in 2981634, 2981885, 2981913, 2982274):
`jobs/env.sh` -> `StdEnv/2026 python/3.14.7` -> `desktop/launchers.sh` (Xvfb,
dbus, XFCE + explicit xfwm4) -> loopback fixture -> headful Chrome/CDP ->
`ffmpeg x11grab` -> `router/catalog.py` -> `mcp/server.py` ->
`mcp/client.py --self-test` -> `mcp/smoke.py` -> `agent/loop.py` (or
`--dry-run`) -> EXIT trap (kill services, release claims) ->
`agent/provenance.py`. `jobs/drive_apps.sbatch` extends this with
`mcp/unix_server.py`, `DESKMCP_CAPABILITIES=core,xtest,cdp,images,a11y,apps`,
`mcp/apps_test.py`, `mcp/peer_client.py` and `jobs/cost_probe.py`.

**External GLM path (v3):** `jobs/provider_probe.sbatch`,
`jobs/external_probe.sbatch` and `jobs/cost.sbatch` run
`jobs/provider_probe.py` in their own `$RUN_ROOT` (status-only reach/shape plus
host-only `provider_host.env` from `~/.claude/settings.json.zai.max` IN-JOB),
then use `deskmcp_with_external_keys()` → `jobs/zai_child.py` to pass
`ANTHROPIC_AUTH_TOKEN` only as a child-process env var. The dedicated external
job makes one real `/v1/messages` call through `agent/loop.py:chat()` with
public tool specs and safe captured header facts; `jobs/cost.sbatch`'s
`--require-external` gate demands a measured zai `cost.json` row. The app drive
keeps `DESKMCP_EXTERNAL_CALLS=0`: screen-derived content never leaves the
cluster. `config/external_providers.yml` (Claude frontier) stays disabled.

**Provenance ordering is a correctness property:** services must be stopped and
their logs settled before `manifest.json` hashes them. `jobs/launch-desktop.sh`
does this in its EXIT trap; `jobs/drive_apps.sbatch` stops its own app PIDs,
clients and Xvfb before calling provenance. Job 2986404 caught the opposite
ordering as three `manifest_hash` mismatches (X-connection errors appended
after the manifest was written).

## Provenance

Patterned on `/scratch/rahimk/repos/example-using-agenticai/naca-papers/PROCESS.md`
and `open-telemetry/semantic-conventions-genai`: one event per tool call with
args, model/endpoint, latency, hashed observation and redaction decision;
`tools.json`, `capabilities.json` and `catalog.json` snapshots make a run
reproducible; `cost.json` records provider/model/role/endpoint/tokens/latency.
Every failed run's log is retained in a `job id -> outcome -> what changed`
changelog. A green exit code is not a result: the app drive and concurrency
acceptance assert programmatic checkers (typed file contents, PNG headers,
ffprobe frames, capability groups, manifest hashes, no cross-job writes) on top
of the exit status.
