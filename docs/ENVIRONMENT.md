# Environment ledger (verified 2026-12-12 unless noted)

Read-only discovery, plus the Phase 0 verification job's output. Anything marked
UNVERIFIED must be checked on a **compute node** inside a job; the login node
does not necessarily share the compute image.

## Slurm / accounts

- Slurm 26.05.4; `JobSubmitPlugins = lua`; `ProctrackType = proctrack/cgroup`;
  `MaxArraySize = 1001`.
- `sacctmgr show assoc user=$USER format=Account,DefaultAccount,QOS`: accounts
  `aip-rahimk` (`interac,normal`), `cc-debug` (`cc-debug,interac,normal`),
  `def-rahimk` (`interac,normal`). **No default account is marked**, so set
  `--account` explicitly; v1 uses `aip-rahimk` to match the project space.
- `sinfo -s`: time tiers 3h, 12h, 1d, 3d, 7d (`cpubase_*`, `gpubase_*`
  families). `gpubase_bygpu_b1*` is the default-looking partition; v1 does not
  set `--partition` (Lua auto-routing).
- `sinfo -h -o "%G" --Node | sort -u`: `gpu:l40s:4(S:0-1)` and
  `gpu:l40s:4(S:0-1),shard:l40s:16(S:0-1)` — fractional GPU is supported.
  **Syntax VERIFIED 2026-12-12** by `sbatch --test-only --gres=...
  jobs/gres_probe.sbatch`: dot notation `gpu:l40s.4:1` and `gpu:l40s.2:1` are
  accepted (also `shard:l40s:1`); the org-policy colon form `gpu:l40s:4:1` is
  REJECTED with "Requested node configuration is not available". The
  `alliance-slurm` skill's `gpu:<type>.<denominator>:1` (count always 1) is the
  correct form. Real allocation VERIFIED by job 2981079 (COMPLETED, `rack01-14`):
  `scontrol show job` gives `gres/shard=2,gres/shard:l40s=2`,
  `CUDA_VISIBLE_DEVICES=0`, `nvidia-smi` reports `NVIDIA L40S, 23034 MiB`
  (half of a 48 GB L40S). `SLURM_GRES` itself prints `none`; the cgroup/GRES
  detail in `scontrol` is authoritative.
- No `slurmrestd`.
- Prolog injects `http_proxy`/`https_proxy=http://squid:3128`,
  `XDG_CACHE_HOME=$SLURM_TMPDIR/cache`, and `SLURM_TMPDIR` (`/tmp` on Vulcan).

## Software (CVMFS / Lmod)

`module spider` results (login node; verify again inside a job):

| Module | Versions seen |
|---|---|
| apptainer | 1.2.4, 1.3.4, 1.3.5, 1.4.5, 1.5.4 |
| nodejs | 18.17.1, 20.16.0, 22.23.4, 24.15.0, 24.22.1, 24.22.3 |
| rust | 1.70.0, 1.73.0, 1.76.0, 1.85.0, 1.91.0, 1.95.0, 1.98.1 |
| python | 3.10.13, 3.11.5, 3.12.4, 3.13.2, 3.14.2, 3.14.7, 3.15.2 |
| ffmpeg | 7.1.1, 9.0.2 |

`module spider` finds **no** xdotool, at-spi2-core, pyatspi, tigervnc or
turbovnc modules. `scipy-stack/2026b` requires `StdEnv/2026` (not 2023), per
`/scratch/rahimk/repos/example-using-agenticai/naca-papers/PROCESS.md`.

## Login-node binaries (NOT the compute image)

Present: `Xvnc`, `Xvfb`, `vncserver`, `websockify`, `xfce4-session`,
`dbus-launch`, `xdpyinfo`, `xrandr`, `xprop`, `xclip`, `xterm`, `import`,
`ffmpeg`, `python3`, `git`, `sbatch`, `salloc`, `srun`, `tigervncserver`.
Missing: `xdotool`, `wmctrl`, `x11vnc`, `scrot`, `xwd`, `google-chrome-stable`,
`chromium`, `fluxbox`, `mutter`, `tint2`. AT-SPI libs absent.

The OOD compute image does have Chrome (patched launcher at
`/var/www/ood/apps/templates/desktops/xfce.sh`), so **compute-node inventory is
authoritative** — run `jobs/phase0.sbatch`.

## Apptainer

No `/etc/subuid` / `/etc/subgid` mapping for this user; no fakeroot lines in
`/etc/apptainer/apptainer.conf` => `apptainer build --fakeroot` from a `.def` is
likely unavailable. `apptainer pull docker://...` is rootless and works.
`/cvmfs/containers.computecanada.ca` exists but is empty on the login node
(UNVERIFIED on compute). Apptainer Docker/OCI caveats: Dockerfile `USER`
ignored, no `ENTRYPOINT` override (use `apptainer exec`), s6/systemd images
don't port, SIF read-only, `--writable-tmpfs` is the only safe parallel-write
mode. The P0 Linux build/services VM in
`/project/aip-rahimk/autonomous-manufacturing/INFRASTRUCTURE.md` is the
sanctioned place for real image builds.

## Storage / network

- `diskusage_report`: /home 21GiB/50GiB (206K/105M files), /scratch
  25GiB/5120GiB (478K/11G), /project aip-rahimk 2516GiB/12TiB, /project
  def-rahimk 2914GiB/5120GiB.
- `git ls-remote https://github.com/<repo>.git HEAD` succeeds from the login
  node for all shortlist repos (see `REFERENCES.md`). No git `http.proxy` and no
  `http_proxy`/`https_proxy` in the login environment; prolog supplies them on
  compute nodes.

## Aleph (hosted inference)

- `/v1` OpenAI-compatible, `/anthropic` Anthropic-compatible; `GET
  /v1/models?all=true` full catalog; `/anthropic/v1/models` always-on chat
  only; `/v1/science/*`, `/v1/vision/*`, `/v1/embeddings`, `/v1/rerank`.
- `TYK_KEY` lives in `~/.aleph_tyk.env`; treat as a password. Never read its
  contents into an agent session, never copy to a settings file.
- PoC / no SLA, scale-to-zero 503s, 7-day max job. "Nothing leaves the cluster".
- 193 model cards in `/scratch/rahimk/repos/aleph/models/`; 16 tools-capable,
  34 vision-capable, 13 reasoning-capable. No Claude-class model.
- UNVERIFIED: whether `/anthropic` forwards client-defined toolsets / beta
  headers; full Claude Code feature parity through the gateway.

## Phase 0 results (job 2980590, 2026-12-12, `compute1`, 13 s, COMPLETED)

Full output: `/scratch/rahimk/agent-desktop/logs/adesk-p0_2980590.out` and
`$SCRATCH/agent-desktop/runs/2980590/probe.txt`.

Verified on a **compute node**:

- `slurm 26.05.5` (login node reports 26.05.4); `$SLURM_TMPDIR=/tmp` writable;
  `$SCRATCH=/scratch/rahimk`; prolog proxy `http://squid:3128` present.
- Present: `Xvfb`, `Xvnc`, `vncserver`, `websockify`, `xfce4-session`,
  `dbus-launch`, `xdpyinfo`, `xrandr`, `xprop`, `import`, `ffmpeg`, `ffprobe`,
  `python3`, `git`, `curl`, `jq`, `xclip`, `xterm`, `xwd`,
  **`google-chrome-stable` at `/usr/bin/google-chrome-stable`**.
- **Missing**: `xdotool`, `wmctrl`, `x11vnc`, `scrot`, `chromium`,
  `computer-use-linux`, and `apptainer` (not on PATH; module needed).
- Libraries present: `libatspi.so.0`, `libXtst.so.6`, `libX11.so.6`,
  `libpng16`, `libjpeg` — so the AT-SPI/XTEST **libraries** exist even though
  the helper binaries and `pyatspi` Python module do not (`gi`/PyGObject IS
  present; check for `Atspi-2.0.typelib` in Phase 0.5).
- `python3 -I`: `pyatspi False`, `gi True`, `mcp False`, `PIL False` — a venv
  with `mcp` (Alliance wheelhouse) is needed for Python MCP adapters.
- `Xvfb` + `xdpyinfo` gate works at 1440x900x24.
- `apptainer/1.5.4` **requires `StdEnv/2026`** (`module spider apptainer/1.5.4`:
  "You will need to load all module(s) ... StdEnv/2026"). The naive
  `module load apptainer/1.5.4` in the probe failed for that reason; job scripts
  must `module --force purge; module load StdEnv/2026` first. Same prerequisite
  applies to `scipy-stack/2026b`.
- `/cvmfs/containers.computecanada.ca` is **not mounted** on the compute node.
- `scontrol show node compute1`: `Gres=(null)`, `CfgTRES=cpu=64,mem=128794M`;
  `sinfo -h -o "%G" --Node | sort -u` still shows the shard-capable GPU nodes.
  Fractional syntax still UNVERIFIED — needs a GPU-node probe in Phase 0.5.
- Aleph `?all=true`, `/anthropic/v1/models`, `/v1/models` all returned **401**
  without a key => gateway reachable from compute; `~/.aleph_tyk.env` is
  readable from compute (`test -r` yes, contents never read).
- `https://example.com` => `000blocked`: no general internet, only the
  whitelisted proxy. Docs RAG POST returned 422 because the probe's JSON was
  over-escaped (fixed in `jobs/phase0.sbatch`; re-probe in Phase 0.5).
- `REDACTION_SELF_TEST=CLEAN` (sentinel did not appear in probe output/log).

Consequences for v1: no image is needed for Chrome/XFCE/Xvfb; do need
`xdotool`/`wmctrl` (staged binaries or a pulled SIF) and a `StdEnv/2026` module
stack. Git clones through the proxy must be attempted from a job
(`jobs/clone_refs.sbatch`).

## Phase 0.5 results (job 2980936, `compute1`, 43 s, COMPLETED)

Full output: `/scratch/rahimk/agent-desktop/logs/adesk-p05_2980936.out`; logs and
frames in `$SCRATCH/agent-desktop/runs/2980936/`.

- `StdEnv/2026` fix works: `apptainer_version=apptainer version 1.5.4`.
- Docs RAG JSON fix works: `docs_api_status=200`.
- `Atspi-2.0.typelib` IS present at
  `/usr/lib/x86_64-linux-gnu/girepository-1.0/Atspi-2.0.typelib`, so a
  `gi.repository.Atspi` a11y-tree adapter is possible even though `pyatspi` is
  absent. `computer-use-linux` still MISSING.
- `Xvfb` + `dbus-launch` + `xfce4-session` came up; `~/.config` mtime unchanged
  (`home_config_before == home_config_after`), XDG config in `/tmp/adesk_<slot>`.
- Loopback fixture served 200 with the expected `<title>`.
- `ffmpeg x11grab` works: `frames=10`, `mp4_bytes=183432`, `import` screenshot
  produced 296 bytes (a blank root — Chrome window was not mapped yet).
- **Chrome CDP is slow, not broken**: `chrome.log` shows `DevTools listening on
  ws://127.0.0.1:27488/...` at ~21 s, but the probe's 20 s gate had already
  expired, so `cdp_version`/`cdp_targets` printed empty. D-Bus/UPower/AIA
  errors in `chrome.log` are noise. Gate raised to 60 s in
  `jobs/phase05.sbatch` and `desktop/launchers.sh`.
- `xprop -root _NET_SUPPORTING_WM_CHECK` was unset => no EWMH window manager:
  `xfwm4` is now started explicitly if available.
- Port/display derivation from `SLOT=jobid*8+array_task_id` produced
  `display=:688 cdp_port=27488 fixture_port=10936 mcp_port=47488`; two loopback
  listeners were visible at teardown.

## Clone gather result (job 2980919, 37 s, COMPLETED)

All **8** shortlist repos cloned successfully over HTTPS through
`http://squid:3128` on the compute node; HEADs and licenses pinned in
`third_party/CLONES.md`. ~400 MiB in project space. So GitHub HTTPS *is* on the
allowlist even though `https://example.com` is blocked.

## Phase 0.5 rerun (job 2981435) — all gates green

With the 60 s CDP gate and explicit `xfwm4`:
`apptainer_version=apptainer version 1.5.4`, `docs_api_status=200`,
`Atspi-2.0.typelib` present, `xdpyinfo=yes`, `xfce_running=yes`,
`xprop_root=_NET_SUPPORTING_WM_CHECK(WINDOW): window id # 0x600032`,
`cdp_wait_seconds=1`, `cdp_version={"Browser":"Chrome/157.0.8103.38",...}`,
`cdp_targets` includes the loopback fixture page, `frames=10`,
`mp4_bytes=337294`, `home_config_before == home_config_after`,
`loopback_listeners=2`. So a real headful browser, an EWMH WM, an a11y typelib
and screen recording all work on a plain CPU compute node with no image build.

## Eval / self-test job (2981455, COMPLETED 4 s)

All six stdlib self-tests PASS (`checkers`, `router`, `retry`, `mcp/client`
redaction, `approvals`, `budget`), `tools.json count=18`, all **8 deterministic
fixtures passed** with programmatic checkers, `PROVENANCE=done files=25
redaction=CLEAN`. First attempt (2981381) exposed two genuine bugs — the client
self-test injected a non-key-shaped sentinel into args, and `Budget.tick()`
was off by one at the step cap — both fixed; `jobs/run_eval.sbatch` now uses
`set -e` so a failing self-test fails the job instead of hiding in `.err`.

## Real desktop + SWARM-LITE (jobs 2981634, 2981885, 2981913)

`jobs/desktop.sbatch` (8 cores/24G/1h) runs the full chain on a CPU node in
~20 s: `StdEnv/2026 python/3.14.7`, Xvfb+dbus+XFCE+xfwm4, loopback HTML
fixture, headful Chrome/CDP, ffmpeg x11grab, live Aleph catalog
(`CATALOG=ok models=108 tools=9 vision=19 reasoning=7`), 18 MCP tools,
10 traced `tools/call` events, 193 KB screenshot, `session.mp4`,
`DRY_RUN=OK`, `PROVENANCE=done files=17 redaction=CLEAN`.
`mcp/client.py` originally returned the MCP `result.content` wrapper, hiding
`TOOL_DENIED`; `result_text()` fixed it and the rerun printed
`SMOKE_RESULT ok=10/10` with `run_shell` reported `denied`.

SWARM-LITE (`sbatch --array=0-3 jobs/swarm_lite.sbatch`, job 2981913) gave four
COMPLETED tasks with **distinct** displays `:112`, `:121`, `:130`, `:107`, CDP
ports `35312/35321/35330/35307`, `$TMP` dirs and `$RUN_ROOT` suffixes
(`2981914_0` … `2981913_3`), on `compute1` and `compute2`. Each printed
`SMOKE_RESULT ok=10/10`, `PROVENANCE=done files=17 redaction=CLEAN`, empty
stderr; no cross-task writes. This confirms the array-isolation fix in
`jobs/env.sh` (`SLOT=jobid*8+array_task_id`).

> **v2 correction (2026-12-12):** distinct numbers on four array tasks did not
> prove isolation — v1's readiness gates checked *liveness*, and `SLOT`
> wrapped every 8 tasks/700 displays. All modulo derivations are replaced by
> `jobs/allocate.py`'s atomic claims under `/tmp/adesk_claims`, OS-assigned
> ports, `jobs/verify_claims.py` ownership gates, and per-run caches. The
> acceptance evidence is `ALLOC_RESULT`, `ALLOC_CONCURRENCY`,
> `OWNERSHIP_GATE=PASS`, and `ISOLATION_RESULT ... conflicts=0` (see
> `docs/CHANGELOG.md`); the historical rows above are kept unchanged.

## Live agent loop (job 2982274) and science (2982275)

`ADESK_RUN_AGENT=1 sbatch jobs/desktop.sbatch` ran the real provider-neutral
loop against Aleph `/v1/chat/completions` in 48 s: 13 steps, 12 tool calls,
`qwen38-27b`, correct `#out` readback `submitted:adesk` via the browser
connector tools, 69 recorded frames, `redaction=CLEAN`, no external calls.
So the tools-capable Aleph chat endpoint accepts the tool-use loop; a single
model sufficed because no error-driven fallback triggered.

The science job (2982275) loaded `StdEnv/2026 scipy-stack/2026b`
(Python 3.15.2, numpy 2.5.3) and produced a spectrally converged
Orr–Sommerfeld eigenvalue `0.26156594-0.00007779i` at α=1, R=5772.22, with
two-level refinement and Reynolds–Orr conservation gates passing. The
documented `0.26471842+0i` reference does not match α=1 with this half-width
Reynolds-number convention (delta 3.15e-3). The α sweep (2982451) found the
established neutral critical point at α=1.02056:
`c = 0.26400174-0.00000000i`, ~1e-6 from the published `0.26400074`. Running
the same four gates at that α with that independent reference (2982519) gave
**4/4 PASS** (baseline error 1.0e-6, refinement delta 1.3e-12, energy balance
error 1.4e-4, `redaction=CLEAN`). No tolerance was loosened; `PROCESS.md`'s
value is an open question for a human/source check.

`jobs/router_probe.sbatch` (2982533) verified capability routing over the live
catalog: four roles (`planning`, `summarize`, `perception`, `science`), three
distinct models called successfully (`qwen38-27b`, `qwen4-35b-a3b`,
`gemma-4-31b`), `frontier=None`, `redaction=CLEAN`.

Still UNVERIFIED: whether `/anthropic` forwards client-defined toolsets/beta
headers, external API host allowlist membership, and the
`computer-use-linux` / `mcp-vnc` sidecars.

## 2026-12-14 cutover (v3)

The checkout moved to `/project/aip-rahimk/slurm-deskmcp` with a `DESKMCP_` /
`deskmcp-*` prefix rename. New job I/O root: `/scratch/rahimk/slurm-deskmcp/`
(`{logs,runs,cache,hf_cache,images}`); no symlink bridge at the old scratch
root, so the historical paths above stay verbatim and their files remain where
they were. A checkout-only compatibility symlink sits at
`/project/aip-rahimk/agent-desktop-ood`.

- Reach verdict (3036021): `PROVIDER_REACH status=reachable host=https://api.z.ai
  anthropic=401 openai=200 shape=anthropic_compat
  chat_path=/api/anthropic/v1/messages`, `EGRESS_GATE usable=True`,
  `MODEL_FACT_GATE=PASS`. This resolves the "external API host allowlist
  membership" question for this host.
- Real GLM calls (3036229, 3036234, 3036335) with public text only; toolset and
  opt-in `anthropic-beta` header forwarding verified through our own
  `/anthropic` adapter. DRAC consultation on data residency remains
  outstanding; the Claude frontier flag stays off.
- `computer-use-linux` / `mcp-vnc` sidecars still cannot build behind Squid
  (npm 000); the stdlib ctypes XTEST/CDP/AT-SPI fallback remains authoritative.
