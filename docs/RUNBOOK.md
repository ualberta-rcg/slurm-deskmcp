# Runbook

Everything runs through Slurm. Nothing here requires editing `/var/www/ood`,
`/etc/ood`, any system config, or any credential file. Do not run Python,
compile code, `pip install`, or clone on the login node.

## 0. Prerequisites (lightweight, login node)

```bash
cd /project/aip-rahimk/slurm-deskmcp
mkdir -p $SCRATCH/slurm-deskmcp/{logs,runs,cache,images}
sinfo -h -o "%G" --Node | sort -u          # GPU names, never guess
module spider apptainer                     # module versions, never guess
```

The verified ledger is `docs/ENVIRONMENT.md`. Account `aip-rahimk` matches the
project space; every job sets `--account`, `--time`, `--mem`,
`--cpus-per-task`, and never `--partition` (Lua auto-routing).

## 1. Verify the compute image

```bash
sbatch --wait jobs/phase0.sbatch           # 2 cores / 4G / 15 min
sbatch --wait jobs/phase05.sbatch          # Xvfb+XFCE+Chrome/CDP+x11grab smoke
cat $SCRATCH/slurm-deskmcp/logs/deskmcp-p05_<jobid>.out
```

Phase 0.5 gates: `xdpyinfo=yes`, `cdp_version` non-empty, `fixture_http=200`,
`frames>0`, `screenshot` non-zero bytes, `home_config_before ==
home_config_after` (no writes to `~/.config`), and `apptainer_version` present
once `StdEnv/2026` is loaded. Submit `jobs/phase05.sbatch` twice to confirm the
two runs print different `display=` and port values.

Fractional GPU syntax (dot vs colon) was settled on 2026-12-12 by:

```bash
for g in gpu:l40s.4:1 gpu:l40s:4:1 gpu:l40s.2:1 shard:l40s:1; do
  printf '=== %s\n' "$g"
  sbatch --test-only --parsable --gres="$g" jobs/gres_probe.sbatch 2>&1
done
sbatch --parsable --gres=gpu:l40s.2:1 jobs/gres_probe.sbatch   # job 2981079
```

Result: dot notation `gpu:l40s.4:1` and `gpu:l40s.2:1` accepted, colon form
`gpu:l40s:4:1` rejected ("Requested node configuration is not available"), and
`shard:l40s:1` accepted. The `alliance-slurm` skill's
`gpu:<type>.<denominator>:1` (count always 1) is authoritative, despite the
org policy's misleading colon shorthand. Never use bare `gpu:N`. Job 2981079
confirmed the real `gpu:l40s.2:1` allocation after a ~2 h wait:
`gres/shard=2,gres/shard:l40s=2`, `CUDA_VISIBLE_DEVICES=0`, and `nvidia-smi`
showing `NVIDIA L40S, 23034 MiB` (half of 48 GB). `SLURM_GRES` prints `none`;
check `scontrol show job` for the GRES detail.

## 2. Gather clones (off the login node)

```bash
sbatch --wait jobs/clone_refs.sbatch       # HTTPS-only, shallow
cat $SCRATCH/slurm-deskmcp/logs/deskmcp-clones_<jobid>.out
```

Paste the `OK <name> <repo> <HEAD>` lines into `third_party/CLONES.md`. The
compute nodes have only a whitelisted Squid proxy; `https://example.com` was
`000blocked` in Phase 0, so failed clones are expected until the allowlist is
confirmed. Keep `REFERENCES.md` as the gather catalog in that case.

## 2b. Collision-proof allocation (v2)

Every job sources `jobs/env.sh`, which runs `jobs/allocate.py` **inside** the
job. Displays (100–999) and 14 loopback ports are claimed with `O_CREAT|O_EXCL`
files in node-local `/tmp/deskmcp_claims`; each port comes from `bind(127.0.0.1, 0)`
and its socket stays held until `allocation.json` (0600) and `allocation.env`
are written. The env file supplies `DISP`, `CDP_PORT`, `MCP_PORT`,
`DESKMCP_FIXTURE_PORT`, `VNC_PORT`, `WEB_PORT`, `DESKMCP_SIDECAR_PORT`,
`DESKMCP_EVAL_PORTS`, `DESKMCP_ALLOC_ID`, and per-allocation
`TMP`/`XDG_CACHE_HOME`/`HF_HOME` (job/array id + allocator PID, so two
allocations inside one job cannot share caches). Nothing is derived from the job
id modulo. Stale claims are reclaimed only when the PID is
dead and older than the 24 h TTL; `--release` (EXIT trap) removes only claims
whose token matches this run's `allocation.json`.

`jobs/verify_claims.py` checks job/array id, owner PID, claim files, X-lock PID
and `/health` token echoes before any readiness signal is trusted; a foreign
service on a reused port must yield `OWNERSHIP_GATE=FAIL`.

```bash
sbatch --wait jobs/allocator_probe.sbatch        # ALLOC_RESULT, ALLOC_CONCURRENCY,
                                                 # OWNERSHIP_GATE=PASS, FOREIGN_GATE=FAIL
sbatch --array=0-15 jobs/isolation.sbatch        # overlapping allocated desktops
sbatch --wait jobs/desktop.sbatch                 # plus 3 more independent desktop jobs
DESKMCP_ISOLATION_JOBS="<job ids>" sbatch --wait jobs/isolation_check.sbatch
```

`ISOLATION_RESULT ok=N/N conflicts=0` from `evals/isolation_check.py` joins the
concurrent `allocation.json` + `manifest.json` bundles: per-node display/port/TMP
uniqueness, global uniqueness of `$SCRATCH` paths, released claims, no
cross-job writes, manifest hashes and `REDACTION_SELF_TEST=CLEAN`. Array tasks
receive distinct `SLURM_JOB_ID`s (2986305 for task 7, 2986310–2986316 for tasks
0–6), so `--job-ids` on the array's `sbatch --parsable` id sees only one task.
Scope an array acceptance with the epoch captured before submission instead:

```bash
since=$(date -u +%s)
# ...submit the array and the other jobs...
DESKMCP_ISOLATION_SINCE=$since sbatch --wait \
  --dependency=afterany:<array_id>:<job_id>:... jobs/isolation_check.sbatch
```

`--dependency=afterany` + `sbatch --wait` gives one completion notification
without polling.

## 2c. Control layer, peer transports and staged sidecars (v2)

```bash
sbatch --wait jobs/control_probe.sbatch   # syntax, gating, XTEST, images, semconv, peers
sbatch --wait jobs/sidecars.sbatch        # pinned-clone staging + stdlib fallback
```

`jobs/control_probe.sbatch` starts the allocated Xvfb display, the loopback
`/mcp` sidecar and `mcp/unix_server.py`, then checks `CAPABILITIES_RESULT`
(groups + `capabilities.json`), `FAIL_CLOSED_GATE` (unknown capability names
collapse to `core`), `CONTROL_RESULT` (`REGISTRY_GATE`, `XTEST_GATE`,
`IMAGES_GATE`, `CLOSED_TOOLS_GATE`, `SEMCONV_GATE`, `A11Y_GATE` when ready),
and `PEER_RESULT`/`PEER_TRANSPORTS ok=2/2` from `mcp/peer_client.py` over stdio
and the node-local Unix socket. `jobs/sidecars.sbatch` copies pinned clones into
`$SLURM_TMPDIR` and attempts checksum-verified Rust/Node sidecars with bounded
timeouts; npm 000 is a logged, expected failure (`SIDECAR_DOCTOR`), and the
stdlib `ctypes XTEST`/CDP/AT-SPI layer is re-tested as the authoritative
fallback. See `docs/INTER_AGENT.md` for attaching another AI and
`mcp/sidecars.md` for the hybrid-adoption matrix.

## 2d. Runtime providers, role routing and cost (v2)

```bash
sbatch --wait jobs/provider_probe.sbatch   # syntax + self-tests + status-only GLM egress
sbatch --wait jobs/external_probe.sbatch   # one real GLM /v1/messages call + toolset/headers
sbatch --wait jobs/router_probe.sbatch     # >=3 roles, >=3 routes, redacted provider view
sbatch --wait jobs/cost.sbatch             # real public-text calls per role, cost.json
```

**2026-12-14 cutover:** the checkout is `/project/aip-rahimk/slurm-deskmcp`
(a symlink remains at the old checkout path for the harness cwd), env prefix is
`DESKMCP_`, job names are `deskmcp-*`, and all job I/O goes to
`$SCRATCH/slurm-deskmcp`. Pre-cutover artifacts (85 run dirs, 176 logs) stay at
`/scratch/rahimk/agent-desktop/` with `adesk-*` names; historical log paths in
`docs/CHANGELOG.md` and `docs/ENVIRONMENT.md` are kept verbatim. There is **no
symlink bridge** at the old scratch root. The fake sentinel literal
`ADESK_FAKE_TOKEN_7f3c91e0b4a` is frozen for redaction-test comparability.

`config/providers.json` holds `aleph` (on-cluster `/v1`), `zai` / GLM
(`/v1/messages` or `/v1/chat/completions`, probe-decided) and a disabled
`openai_compat` template. `api_key_env` / `base_url_env` are **names**, never
values. Runtime overrides: `DESKMCP_PROVIDERS`, `DESKMCP_PROVIDER_<ID>_BASE_URL`,
`..._CHAT_PATH`, `..._KEY_ENV`, `DESKMCP_ROLE_<ROLE>_MODEL`,
`DESKMCP_COST_SPLIT='aleph:3,zai:1'`, `DESKMCP_EXTERNAL_CALLS=0|1`,
`DESKMCP_ALWAYS_UP_ONLY=1`, `DESKMCP_PROVIDER_ZAI_MODEL`,
`DESKMCP_PROVIDER_ZAI_BETA` and `DESKMCP_ZAI_BETA` (public beta token for the
external probe). No key on an `sbatch` line or `--export`;
`deskmcp_with_external_keys()` in `jobs/env.sh` sources `~/.aleph_tyk.env` for
`TYK_KEY` and `exec`s `jobs/zai_child.py`, which reads
`~/.claude/settings.json.zai.max` IN-JOB and passes `ANTHROPIC_AUTH_TOKEN` only
as a child-process env var. The settings file is never opened by an agent
session; `config/permissions.yml deny.paths` includes it.

`jobs/provider_probe.py` reads `settings.json.zai.max` IN-JOB, keeps only the
base URL host/path, model NAMES and env key NAMES, and proves the token value
cannot reach any artifact (sentinel self-test). It writes host-only
`provider_host.env` (`DESKMCP_PROVIDER_ZAI_BASE_URL` plus
`DESKMCP_PROVIDER_ZAI_MODEL` from safe facts, `MODEL_FACT_GATE=PASS`) — never
the full `ANTHROPIC_BASE_URL`, whose `/api/anthropic` path is already in the
probe-decided `chat_path` and would be duplicated by the adapter.
`PROVIDER_REACH` reports status codes for both API shapes; if they are
indistinguishable the shape stays `unknown` and the external route stays gated
— **no guessing**. `provider_reach.json` is the only thing that can flip
`egress_verified`, and only for the matching host. Every GLM-using job runs
this probe in its OWN `$RUN_ROOT` first, then sources `provider_host.env`.

`jobs/external_probe.sbatch` is the dedicated GLM acceptance: status-only
reach/shape, `EGRESS_GATE`, then one real `/v1/messages` call through
`agent/loop.py:chat()` with static public tool specs (`TOOLSET_FORWARD`,
`tools_sent=yes`), safe captured header facts (`HEADER_FORWARD` checks
`anthropic-version` and opt-in `anthropic-beta`), and its own measured
`cost.json`. `EXTERNAL_RESULT ok=yes` requires a real `provider=zai` call with
tokens > 0 and no key-shaped strings. `jobs/cost.sbatch` uses
`--require-external` on `cost_probe.py` to demand `providers>=2` and
`external_calls>=1` (`EXTERNAL_MODEL_GATE=PASS` fails closed on a missing model
so an Aleph-only run cannot look green). `jobs/drive_apps.sbatch` keeps
`DESKMCP_EXTERNAL_CALLS=0`, so screen-derived content never leaves the cluster.

`jobs/cost_probe.py` makes one real, public-text call per role through the
shared `router/adapters`, recording `provider/model/role/endpoint/tokens/
latency/cost_units` in `cost.json`. Each role starts at a different offset in
the live `fallback_routes()` list (weighted round-robin), so the cost split
actually reaches multiple models rather than sending every role to route[0].
`COST_GATE` requires >=4 roles, >=3 routes and >=4 measured calls;
`COST_RESULT` honestly reports the provider count and `external_calls` rather
than asserting a provider that Squid blocks. Job 2986134: 5 calls, 5 distinct
always-up Aleph models (`qwen38-27b`, `qwen4-35b-a3b`, `gemma-4-31b`,
`gemma-4-26b-a4b`, `gpt-oss-120b`), `providers=1` because Z.ai is not
allowlisted, `external_calls=0`, `COST_GATE=PASS`. That is a multi-model cost
split, not a claim of multi-provider egress.

## 3. The real desktop job

```bash
sbatch --wait jobs/desktop.sbatch                  # key-free contract smoke
DESKMCP_RUN_AGENT=1 sbatch --wait jobs/desktop.sbatch   # needs TYK_KEY in-job
```

`jobs/desktop.sbatch` -> `jobs/launch-desktop.sh`:
`env.sh` (`jobs/allocate.py`) -> `StdEnv/2026`/python ->
`desktop/launchers.sh` (Xvfb, dbus, XFCE) -> `jobs/verify_claims.py` ownership
gate -> loopback fixture -> Chrome/CDP -> `ffmpeg x11grab` -> `router/catalog.py`
-> `mcp/server.py` -> `jobs/verify_claims.py --health` -> `mcp/client.py
--self-test` -> `mcp/smoke.py` ->
`agent/loop.py` (or `--dry-run`) -> EXIT trap -> `agent/provenance.py`.

Expected on stdout: `python=...`, `fixture_http=200`, CDP and MCP "up" lines,
`SMOKE_RESULT ok=N/N`, `DRY_RUN=OK` or `AGENT_RUN=done`, `frames=N`,
`PROVENANCE=done ... redaction=CLEAN`, `bundle=$RUN_ROOT`.

**v2 correction:** the v1 `TOOL_UNAVAILABLE` expectation for `desktop.click`/
`type`/`key`/`scroll` no longer holds. `mcp/registry.py` overrides them with
`mcp/x11.py`'s ctypes XTEST backend whenever the `xtest` group is ready, and
`desktop.a11y_tree` with the real AT-SPI tree; a failing doctor hides the group
from `tools/list` instead of listing a broken tool. `run_shell` must still be
reported `denied`.

First real run (2981634, 18 s, COMPLETED) verified the whole chain plus a live
catalog (`CATALOG=ok models=108 tools=9 vision=19 reasoning=7`), 18 tools in
`tools/list`, 10 traced `tools/call` events, a 193 KB screenshot, `session.mp4`,
`DRY_RUN=OK`, and `PROVENANCE=done files=17 redaction=CLEAN`. Its
`SMOKE_RESULT ok=9/10` exposed a genuine bug: `mcp/client.py` returned the MCP
`result.content` wrapper instead of the tool's own text payload, so the smoke
could not see `TOOL_DENIED`. Fixed with `result_text()` (also used by
`agent/loop.py`); rerun must print `ok=10/10`.

## 4. Evals and swarm

```bash
sbatch --wait jobs/run_eval.sbatch
sbatch --array=0-3 jobs/swarm_lite.sbatch
cat $SCRATCH/slurm-deskmcp/runs/<jobid>/evals/summary.json
```

`run_eval.sbatch` bundles six stdlib self-tests (`checkers`, `router`, `retry`,
`mcp/client` redaction + unwrap, `approvals`, `budget`) plus the 8 deterministic
fixtures in one short job. Verified 2981455 and 2981681: all self-tests PASS,
`EVAL_SUMMARY passed=8/8`, `PROVENANCE=done files=25 redaction=CLEAN`.

SWARM-LITE verified in job 2981913: four COMPLETED array tasks, distinct
displays (`:112`, `:121`, `:130`, `:107`), CDP ports, `$TMP` and `$RUN_ROOT`
suffixes, each `SMOKE_RESULT ok=10/10` and `redaction=CLEAN`, no cross-task
writes. Check the four `deskmcp-swarm_<jobid>_<taskid>.out` logs and the four
`manifest.json` files.

The zero-change RFB prototype is `sbatch jobs/vnc_proto.sbatch`: it stages the
pinned `mcp-vnc` clone into `$SLURM_TMPDIR`, runs `npm ci`/`npm run build` with
`nodejs/24.22.3`, starts Xvnc instead of Xvfb on the same display, and drives
`tools/list` + `vnc_screenshot`/`vnc_move_mouse`/`vnc_key_press` through
`mcp/stdio_client.py`. Its `tools_vnc.json`, `events.jsonl` and
`vnc_screenshot.png` land in `$RUN_ROOT`. npm registry access through Squid is
unverified; `NPM_INSTALL=FAILED` means gather-only for this path.

The one real science task is `sbatch jobs/science.sbatch`: `StdEnv/2026
scipy-stack/2026b`, a Chebyshev-collocation Orr–Sommerfeld solver for the
Lessen 1950 known-answer case (α=1, R=5772.22, `c = 0.26471842+0i`), and four
programmatic gates (baseline match, eigen-residual convergence, two-level mesh
refinement, Reynolds–Orr conservation balance). Only `SCIENCE_GATES ...` with
four `PASS` values counts; `RESULTS.md`, `eigenvalues.json` and `gates.json` land
under `$RUN_ROOT/science/`. Keep every failed run's log as with the other jobs.

The documented `c = 0.26471842+0i` at α=1 does not match the standard
half-width Poiseuille OS problem; the α sweep (2982451) reproduced the
established neutral critical point `c = 0.26400174-0.00000000i` at α=1.02056
instead. So the accepted science run is:

```bash
DESKMCP_SCIENCE_ALPHA=1.02056 DESKMCP_SCIENCE_REFERENCE=0.26400074 sbatch jobs/science.sbatch
# DESKMCP_SCIENCE_PROBE=1 sbatch jobs/science.sbatch   # repeat the alpha sweep
```

Job 2982519 printed `SCIENCE_GATES` with 4/4 PASS. The multi-model acceptance
job is `sbatch jobs/router_probe.sbatch`: job 2982533 called three distinct
Aleph models successfully, selected four roles from the live catalog, and
confirmed `frontier=None`. For an array, `$RUN_ROOT` gets an `_<taskid>` suffix
and v2 claims `DISPLAY`/ports/`$TMP` through `jobs/allocate.py` (see §2b);
v1's `jobid*8 + array_task_id` derivation is gone.

## 4b. Extra tests and the real-web browse

```bash
sbatch --wait jobs/host_probe.sbatch     # 2 cores/2G/15 min, status codes only
sbatch --wait jobs/extra_tests.sbatch    # full desktop + 14 hard gates
cat $SCRATCH/slurm-deskmcp/logs/deskmcp-extra_<jobid>.out
```

`jobs/host_probe.sbatch` prints `HOST_PROBE url=... status=... bytes=...` for
Amazon (home + `/s?k=usb%20cable`), GitHub, npm, the docs API and
`example.com` as a negative control. It never dumps response bodies: external
page content is untrusted data. Phase 0 established that the compute nodes have
only a whitelisted Squid proxy, so a `000`/`403` for Amazon is a real finding,
not a broken harness.

`jobs/extra_tests.sbatch` sets `DESKMCP_EXTRA_TESTS=1` and reuses
`jobs/launch-desktop.sh`; the smoke/agent step is replaced by
`mcp/extra_tests.py` (plus an in-job `ast.parse` syntax gate). The suite checks
X/EWMH/CDP, the MCP protocol and v1's 18 tools as a subset of the v2 list, shell denial and unknown
tools, connector-driven fixture readback, X screenshot, Slurm/docs/router
tools, CDP target lifecycle (`open`/`activate`/`close`), the allowlist, and a
**real headful browse**: it opens an Amazon URL through `browser.open`, then
`mcp/cdp.py` (stdlib RFC6455 client) uses `Runtime.evaluate` to read the live
page title/URL/headings/product cards and `Page.captureScreenshot` to save
`$RUN_ROOT/extra/browse.png`. Results land in
`$RUN_ROOT/extra/{results,http_statuses,browse,targets}.json`, with the usual
`events.jsonl` trace and provenance bundle. Look for `EXTRA_RESULT ok=N/N`,
`BROWSE_RESULT ...`, `AMAZON_ITEMS count=N`, `REDACTION_SELF_TEST=CLEAN`.
`AMAZON_ITEMS` is informational: it reports what the browser actually saw, and
a blocked host is reported rather than faked as a pass. `BROWSE_RESULT` prints
both `curl_allowlist_amazon=` (raw status probe) and `chrome_amazon=` (real DOM
readback), because Chrome's proxy path and curl can disagree: job 2984233 read
a live `https://www.amazon.com/s?k=usb%20cable` page with 12 product cards and
`headful_browse_cdp_readback=PASS` even though curl's status probe said no.

**v2 verification (job 2984233):** `EXTRA_RESULT ok=16/16 failed=none`,
`MIRROR_BROWSE_RESULT items=6`, `AMAZON_ITEMS count=12`, CDP readback of the
real Amazon URL (not `about:blank`), `OWNERSHIP_GATE=PASS`,
`REDACTION_SELF_TEST=CLEAN`, `PROVENANCE=done files=26 redaction=CLEAN`. This
confirms `--password-store=basic --use-mock-keychain` removed the GNOME keyring
modal that blocked Chrome's renderer in 2983253; the strict 16-gate suite was
not loosened.

To separate "the proxy blocks Amazon" from "the browse/extraction path is
broken", the fixture server also serves `/amazon`: an Amazon-**shaped** local
mirror with six clearly SYNTHETIC `[data-component-type="s-search-result"]`
cards. The suite opens it through the same `browser.open` + CDP DOM path and
requires ≥5 extracted items (`MIRROR_BROWSE_RESULT`, `MIRROR_ITEM` lines,
`$RUN_ROOT/extra/browse_mirror.png`). A green mirror test is evidence for the
tool ladder, **not** a claim of live Amazon access.

## 4c. End-to-end app drive and concurrency acceptance (v2)

```bash
sbatch --wait jobs/drive_apps.sbatch
sbatch --array=0-7 jobs/drive_apps.sbatch
sbatch --wait jobs/isolation_check.sbatch
```

`jobs/drive_apps.sbatch` (8 cores/32G/1 h 30) loads spider-verified
`StdEnv/2026 python/3.14.7 scipy-stack/2026b gnuplot/6.0.3 ffmpeg/9.0.2`,
starts the full allocated Xvfb/XFCE/Chrome/fixture/MCP/Unix-socket stack with
`DESKMCP_CAPABILITIES=core,xtest,cdp,images,a11y,apps` and `DESKMCP_SOM=1`, then
runs `mcp/extra_tests.py` (legacy gates + `KEYRING_FIX`), `mcp/apps_test.py`,
`mcp/peer_client.py`, `jobs/cost_probe.py` and
`evals/apps_checkers.py --finalize`.

Job 2986211 is the clean single-run acceptance: `APPS_TEST_RESULT ok=7/7`,
`XTYPED_FILE=PASS`, `cvmfs_plot=PASS`, `plot_chrome_readback=PASS
png_status=200`, `PLOT_PERCEPTION=PASS`, `dom_snapshot_refs=PASS items=6`,
`COST_GATE=PASS`, `FRAMES=56`, `APPS_RESULT ok=8/8`, `PEER_TRANSPORTS ok=2/2`,
`PROVENANCE=done files=48 redaction=CLEAN`, `REDACTION_SELF_TEST=CLEAN`.
Before provenance, the job stops its own app PIDs (from `apps.json`), clients and
Xvfb and waits for their logs to settle: 2986404 caught three `manifest_hash`
mismatches when the manifest was written while those processes were alive.
`mcp/extra_tests.py` accepts Slurm's real array accounting identity
(`<array_job>_<task>`), since `sacct -j 2986310` returns `2986305_0` — job
2986305's array otherwise produced seven false `mcp_slurm_status=FAIL` gates.

Hard gates are additive: `XTYPED_FILE=PASS` (real XTEST typing into a real
xterm -> exact file-content checker; the terminal is first raised/focused with
`desktop.activate` and clicked at its EWMH geometry, because a maximized Chrome
otherwise owns the focus), `cvmfs_plot` (gnuplot through
`app.launch` + scipy-stack matplotlib PNG headers), `plot_chrome_readback`
(the allowlisted `/file/plot.png` fixture route + `Page.captureScreenshot`,
with explicit target id, matching screenshot/DOM URLs, fixture HTTP 200 and a
programmatic PNG check),
`PLOT_PERCEPTION=PASS` (`image.capture` -> `image.scale` with coordinate
mapping -> bounded `image.content`, `external_provider=False`),
`dom_snapshot_refs` (snapshot `e0..eN` refs + CDP click + synthetic item
extraction; `BROWSE_RESULT`/`AMAZON_ITEMS`), `router_redacted`,
`FRAMES=<n>` with n > 0 (ffprobe over the x11grab recording), `PEER_RESULT`
stdio + Unix, `COST_RESULT` and `APPS_RESULT ok=N/N`. The OSWorld-style
observation ablation is recorded in `$RUN_ROOT/apps/ablation.json` as a result,
never as a gate to loosen. `DESKMCP_EXTERNAL_CALLS=0` in this drive: screen-derived
content stays on-cluster.

The post-provenance `ARTIFACT_GATE=PASS files=5` asserts non-empty `tools.json`,
`capabilities.json`, `cost.json`, `events.jsonl` and `manifest.json` in the
app-drive root (job 2986741). Lighter jobs emit their own subsets by design.

Concurrency acceptance submits the array plus `jobs/desktop.sbatch`,
`jobs/extra_tests.sbatch` and `jobs/run_eval.sbatch` concurrently; then
`jobs/isolation_check.sbatch` asserts `ISOLATION_RESULT ... conflicts=0`,
no cross-job writes, correct claim release, manifest hashes and
`REDACTION_SELF_TEST=CLEAN` for every run. Job output is on `$SCRATCH`, with
`--dependency=afterany` and a bounded `sbatch --wait` for a single completion
notification (no tight polling). Verified in array 2986693 tasks 0–7 plus
2986694/2986695/2986696 and aggregator 2986697:
`ISOLATION_RESULT ok=11/11 conflicts=0 unreleased=0 cross_job_writes=0
manifests=11 REDACTION_SELF_TEST=CLEAN`, `problems={}`, all eight array tasks
`DRIVE_APPS=done status=0` and all suites green.

## 4d. Thorough system drive (v4)

```bash
sbatch --wait jobs/system_drive.sbatch
```

`jobs/system_drive.sbatch` (8 cores/32G/1h30) is the additive "use the system as
usual" acceptance: it reuses the allocated Xvfb/XFCE/Chrome/fixture/MCP/Unix
stack and the existing suites (`mcp/extra_tests.py`, `mcp/apps_test.py`,
`mcp/peer_client.py`, `evals/apps_checkers.py --finalize`, `jobs/cost_probe.py`),
then adds `mcp/system_drive.py`'s gates: `APP_SWEEP_GATE` (launch/observe more
of `mcp/apps.py:CATALOG`; `chrome` skipped because the CDP instance is already
running), `CDP_MULTITAB_GATE` (two live targets, snapshot refs + CDP click,
screenshot-vs-DOM URL agreement), `FIXTURE_LADDER_RESULT ok=8/8` (the eight
`evals/tasks/*.json` driven through `browser.fixture_action`/`fixture_get` and
validated with `evals/checkers.py:check()`, instead of `evals/run_suite.py`'s raw
urllib replay), and `SYSTEM_DRIVE_RESULT ok=N/N`.

It also performs the **in-job software install**: `virtualenv --no-download`
then `pip install --no-index --no-cache-dir <DESKMCP_WHEEL:-six>` from the
Alliance wheelhouse into `$SCRATCH/slurm-deskmcp/venvs/`, followed by a real
import from that venv and `INSTALL_GATE=PASS`. If the wheelhouse is unreachable,
`INSTALL_GATE=FAIL reason=...` and `WHEELHOUSE_UNAVAILABLE` are logged as an
honest negative with `status=1` — no gate loosening, no `--no-index` removal, no
login-node install. `DESKMCP_EXTERNAL_CALLS=0` keeps screen-derived content
on-cluster. All existing markers plus `ARTIFACT_GATE=PASS files=5`,
`PROVENANCE=done ... redaction=CLEAN` and `REDACTION_SELF_TEST=CLEAN` still
apply; final marker `SYSTEM_DRIVE_JOB=done status=0`.

## 4e. Headful Chrome web search (v4)

```bash
sbatch --wait jobs/web_search.sbatch
DESKMCP_SEARCH_QUERY=pixhawk sbatch --wait jobs/web_search.sbatch
```

`jobs/web_search.sbatch` sets `DESKMCP_WEB_SEARCH=1` and reuses the whole
allocated desktop stack via `jobs/launch-desktop.sh`; `mcp/web_search.py`
reuses `mcp/extra_tests.py:Suite.browse()` (`browser.open`/`browser.activate`
through MCP, then CDP `Runtime.evaluate` + `Page.captureScreenshot`) and the
v2 `cdp` group's `browser.dom`/`snapshot`/`screenshot`. It searches Amazon US,
Amazon CA and DuckDuckGo for `DESKMCP_SEARCH_QUERY` (default `pixhawk`), prints
`WEB_SEARCH_START`, `WEB_SEARCH label=...`, `WEB_ITEM`, `AMAZON_ITEMS` and
`WEB_RESULT`, and writes scrubbed 0600 `$RUN_ROOT/web_search/results.json` plus
per-search PNGs. External page text is untrusted DATA; no model calls, no
credential reads. Squid-blocked hosts appear as `chrome-error://chromewebdata/`
honest negatives; `WEB_RESULT ok=yes` requires a real external DOM and Amazon
items (or real web-search body text). Job 3042036: `amazon_items=12`,
`real_dom_pages=1`, amazon.ca and DuckDuckGo blocked, `PROVENANCE=done
files=26 redaction=CLEAN`.

## 5. After a run

```bash
sacct -j <jobid> --format=JobID,State,Elapsed,AllocCPUS,ReqMem,MaxRSS
seff <jobid>
ls -l $SCRATCH/slurm-deskmcp/runs/<jobid>/
```

Look for `events.jsonl`, `tools.json`, `catalog.json`, `session.mp4` (or
`screenshots/`), `SUMMARY.md`, `redaction_audit.json`, `manifest.json`,
`environment.txt`, `slurm.txt`. Promote only small cleaned results to the
project; heavy frames stay on `$SCRATCH` (which is rotated out without warning).

Keep every failed run's log. Append one row to `docs/CHANGELOG.md`: job id ->
outcome -> what changed (also one row per committed code/docs change with a `—`
job id), then **commit the cleaned changelog/docs and push `main`** — committing
is the default workflow, with a scoped PII/credential audit before staging. Do
not commit `.env`, tokens, keys, SIFs, recordings, or run directories (see
`.gitignore`).

## Failure map

| Symptom | Check |
|---|---|
| `Xvfb failed` | `$RUN_ROOT/xvfb.log`, display collision (`display=` values) |
| `CDP did not come up` | `$RUN_ROOT/chrome.log`, `--no-sandbox`, `--proxy-bypass-list` |
| `fixture_http=blocked` | `no_proxy=127.0.0.1,localhost`, port collision |
| `CATALOG=failed` | `TYK_KEY` present in-job, `/v1/models?all=true` status 401 vs 503 |
| `MCP sidecar failed` | `$RUN_ROOT/mcp.log`, port collision, token file 0600 |
| `SMOKE_RESULT` below N/N | per-step `status=failed` line, `TOOL_UNAVAILABLE` is not a failure |
| `frames=FAILED` | `$RUN_ROOT/ffmpeg.log`; fall back to periodic `import` screenshots |
| `redaction=LEAK` | `redaction_audit.json` lists the file; do not copy it out, fix the scrubber |
| `ModuleNotFoundError: matplotlib` in the app drive | `desktop/launchers.sh` prepends `/usr/bin` to PATH after modules load; capture `MODULE_PYTHON` before sourcing it. `sbatch jobs/app_diag.sbatch` prints the interpreter, `sys.path` and a real plot check in 10 minutes |
| `XTYPED_FILE=FAIL` with `new_windows=1` | xterm's WM_NAME is `user@host: cwd`, not "xterm"; the app drive matches the new window by EWMH geometry and excludes Chrome, then uses `desktop.activate` |
| `EXTRA_RESULT ok=17/18 failed=mcp_slurm_status` in an array | Slurm reports array tasks as `<array_job>_<task>` even when `sacct -j` gets the per-task `SLURM_JOB_ID`; the suite checks that identity plus `returncode == 0` |
| `ISOLATION_PROBLEM ... manifest_hash:chrome.log` (or `xfce.log`, `app_logs/*.log`) | services were killed after provenance hashed them; stop the job's own clients/Xvfb before `agent/provenance.py` (`jobs/launch-desktop.sh` does this in its EXIT trap) |
| `ISOLATION_RESULT` covers fewer runs than expected | `DESKMCP_ISOLATION_JOBS` only matches exact `SLURM_JOB_ID`s; array tasks get distinct ids, so use `DESKMCP_ISOLATION_SINCE` |
| `ISOLATION_PROBLEM ... unreleased_claims=1` but the job printed `ALLOC_RELEASE removed=15 kept=0` | node-local claim names are reusable; the aggregator's own live claims can reuse a released path. `evals/isolation_check.py:own_claim()` now compares the file's `claim_token` instead of just checking existence (fix verified in 3036755) |
| `PROVIDER_REACH ... shape=unknown` / `EGRESS_GATE usable=False` | Z.ai blocked or both API shapes answered identical codes; the probe fails closed by design. Record the honest negative, skip GLM stages, do not guess the shape |
| `EXTERNAL_RESULT ok=no` with `problems=...` | reason codes: `zai_model_missing` (check `provider_host.env` / `MODEL_FACT_GATE`), `toolset_unsupported`/`beta_rejected` (gateway rejected tools or `anthropic-beta`), `call_failed`, `fallback_only`, `no_external_cost_row`. No gate loosening; keep the failed log |
| `ZAI_CHILD=FAIL reason=...` | exception TYPE only, never a token value. Check that `~/.claude/settings.json.zai.max` is readable IN-JOB and has `ANTHROPIC_AUTH_TOKEN` + a model fact; `config/redaction.yml never_print` still applies |
| `INSTALL_GATE=FAIL` / `WHEELHOUSE_UNAVAILABLE` in `jobs/system_drive.sbatch` | `$RUN_ROOT/install.log`; Alliance wheelhouse or `virtualenv` unavailable behind Squid. Honest negative with `status=1`, no `--no-index` removal, no gate loosening |
| `SYSTEM_DRIVE_RESULT` below N/N or `APP_SWEEP_GATE=FAIL` | `$RUN_ROOT/system_drive/gates.json` per-gate detail; `apps.json` liveness, `browser_sweep.json` for CDP targets/screenshot URLs, `fixture_*.json` for ladder items |
| Duplicate `/api/anthropic` in the GLM URL | `provider_host.env` must export only the HOST as `DESKMCP_PROVIDER_ZAI_BASE_URL`; the probe's `chat_path` already carries `/api/anthropic`. Never inject `ANTHROPIC_BASE_URL` into the child env |
