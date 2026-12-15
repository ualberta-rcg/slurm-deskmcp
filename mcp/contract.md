# MCP tool contract (v2)

Public surface: MCP `tools/list` and `tools/call` over three shared-registry
transports — loopback Streamable HTTP at `http://127.0.0.1:$MCP_PORT/mcp`,
stdio (`mcp/stdio_server.py`), and a node-local 0600 Unix socket
(`mcp/unix_server.py`). Each Slurm job has its own endpoint(s); `tools.json`
and `capabilities.json` snapshots are written into `$RUN_ROOT` on startup.
See `docs/INTER_AGENT.md` for how another AI attaches.

## Namespaces

| Namespace | Source | Example tools |
|---|---|---|
| `desktop.*` | `agent-sh/computer-use-linux` (and `hrrrsn/mcp-vnc` in the smoke prototype) | screenshot, window tree / AT-SPI tree, click, type, key, scroll, `get_app_state`; RFB prototype tools verified from `third_party/mcp-vnc/src/server.ts`: `vnc_click`, `vnc_move_mouse`, `vnc_key_press`, `vnc_type_text`, `vnc_type_multiline`, `vnc_screenshot` |
| `browser.*` | `microsoft/playwright-mcp --cdp-endpoint` / `vercel-labs/agent-browser` | navigate, snapshot (`@e1` refs), click, type, read text, evaluate in fixture only |
| `science.*` | Aleph `/v1/science/*`, `/v1/vision/*`, embeddings/rerank | card-driven; `input_map` is the request schema |
| `slurm.*` | Slurm read-only status in v1 | job status; **no cancel** without `ask` |
| `router.*` | `router/router.py` | `list_capabilities`, `select` |
| `image.*` | `mcp/images.py` (v2) | capture, scale, som, content |
| `app.*` | `mcp/apps.py` (v2, gated) | list, launch, state |
| `alliance_docs_query` | `POST https://docs-api.vulcan.alliancecan.ca/query` | `{"question": ..., "top_n": 5}` -> `content`, `source`, `similarity` |

The base `browser.*`/`desktop.*` implementations come from the stdlib sidecar
in `mcp/server.py`; in v2 `mcp/registry.py` overrides the input/a11y/window
tools with the ctypes/AT-SPI backends and adds the `cdp`/`images`/`apps`
surface below (the pinned Rust/Playwright sidecars remain optional staged
paths). `browser.open` uses CDP `PUT /json/new?<url>`, and
`browser.activate`/`browser.close` use a plain-text HTTP helper because those
two CDP endpoints answer `Target activated` / `Target is closing` rather than
JSON. `mcp/extra_tests.py` verifies that lifecycle against real Chrome.

Tool allowlists are enforced by `config/guardrails.yml` and
`config/permissions.yml` before dispatch. `run_shell` is denied
(`COMPUTER_USE_LINUX_ENABLE_SHELL` unset/0 — the Rust sidecar registers that
tool only when it is exactly `1`, and `mcp --listen` refuses to start with it
enabled).

Verified from the pinned clones: `computer-use-linux mcp` is stdio (pass `mcp`
as the ONLY argument); `computer-use-linux mcp --listen 127.0.0.1:<port>` is
Streamable HTTP at `/mcp` with a bearer token from
`COMPUTER_USE_LINUX_MCP_TOKEN_FILE` (file preferred over the env var);
`doctor` gives a JSON readiness report; `mcp --listen` accepts only loopback
binds, rejects `Origin` headers and `Host` mismatches. X11 readiness needs
`xdotool` (keyboard) plus `wmctrl`/`xprop` (windowing) and AT-SPI enabled;
`COMPUTER_USE_LINUX_SCREENSHOT_BACKEND=x11` works on a native X11 session such
as our Xvfb. Phase 0.5 confirmed `Atspi-2.0.typelib` exists but `xdotool`,
`wmctrl` and the CLI are absent. `mcp-vnc` is stdio-only with
`VNC_HOST`/`VNC_PORT`/`VNC_PASSWORD` and Node >= 22 (`nodejs/24.22.3` is a
`module spider`-verified CVMFS version).

## Capability-gated v2 control surface

`mcp/registry.py` is the single source of truth for all three transports:
`configured_groups()` parses `DESKMCP_CAPABILITIES` (default
`core,xtest,cdp,images,a11y`; unknown names fail closed to `core`), `doctors()`
probes readiness per group (cached 60 s), `enabled_groups()` hides groups whose
doctor fails, and `tools_list()` merges `server.TOOLS` with the enabled extras
and `ToolAnnotations`. **Disabled tools are absent from `tools/list` entirely**,
not listed and refused at call time (ood-api rule). `dispatch()` routes v2
extras/overrides first, then the v1 base tools and their `server.allowed()`
gate; results are scrubbed. `capabilities.json` (0600) records groups,
readiness, annotations and tool count; `mcp/capabilities.py --doctor` prints it.

| Group | Backend | Tools (new or overridden) |
|---|---|---|
| `xtest` | `mcp/x11.py` ctypes XTEST | `desktop.geometry`, `desktop.move`, `desktop.drag`, `desktop.batch`, `desktop.windows`, `desktop.activate` (raise/focus an EWMH id and return its absolute geometry), and real `desktop.click`/`type`/`key`/`scroll` overrides |
| `cdp` | `mcp/browser.py` on `mcp/cdp.py` | `browser.navigate`, `browser.snapshot` (`snapshot_id` + `e0..eN`), `browser.dom`, `browser.click` (ref or x,y), `browser.type`, `browser.key`, `browser.screenshot` |
| `images` | `mcp/images.py` + ImageMagick | `image.capture`, `image.scale` (XGA/WXGA + coordinate mapping), `image.som` (`DESKMCP_SOM=1`), `image.content` (on-cluster only) |
| `a11y` | `mcp/a11y.py` AT-SPI | real `desktop.a11y_tree` override (`snapshot_id`, `element_index`, 4000-byte clip) and `desktop.a11y_element` |
| `apps` | `mcp/apps.py` allowlist | `app.list`, `app.launch`, `app.state`; **off by default**, fixed argv only, PID ownership tracked |

`desktop.geometry` defines the absolute X root coordinate space; `image.scale`
returns `coordinate_scale` and `map_to_original` so a vision model's scaled
coordinates can be mapped back. Page/DOM/a11y/screen text is untrusted DATA,
bounded (120 DOM nodes, 200 a11y nodes, 4000-byte clip, 32 actions per batch)
and hashed into events. `image.content` refuses with
`EXTERNAL_SCREEN_CONTENT_FORBIDDEN` when `DESKMCP_EXTERNAL_CALLS=1`.

The v3 external probe (`jobs/external_probe.py`) exercises the
`anthropic_compat` adapter's toolset and header path: `normalize_tools()` maps
public OpenAI-shaped specs to `input_schema`, `ANTHROPIC_VERSION` is sent as
`anthropic-version`, and opt-in `DESKMCP_PROVIDER_ZAI_BETA` adds a validated
`anthropic-beta` header. `normalized_headers()` exposes a safe view (names and
presence, never the Authorization value) for probes. No SDK, and
`openai_compat.py` is never touched by this path.

## Transports

`mcp/transport.py` is the shared JSON-RPC core for `mcp/stdio_server.py` and
`mcp/unix_server.py`: `initialize`, `tools/list`, `tools/call`, notifications
(no reply), `-32001 unauthorized` (constant-time token compare) and
`-32601 method not found`. Every call appends a semconv-decorated, scrubbed
event with a hashed observation. `mcp/unix_server.py` writes `connection.yml`
with **paths only** (`socket`, `peer_token_file`, `tools_json`,
`capabilities_json`, `run_root`, `listener_scope: node_local_only`); the token
value stays in a 0600 file. `mcp/peer_client.py` round-trips both transports
and prints `PEER_RESULT`/`PEER_TRANSPORTS`.

## Event schema (`events.jsonl`, append-only)

```json
{"ts": "...", "job_id": "...", "step": 3, "tool": "desktop.click",
 "args": {"...": "..."}, "model": "qwen3-235b", "endpoint": "/v1/chat/completions",
 "latency_ms": 123, "observation_sha256": "...", "redaction": "clean"}
```

Every event must carry `job_id`, `step`, `model`, `tool`, and a timestamp:
"every action traces back to you". No key-shaped strings, no Authorization
headers, no credentials in args or observations; hashed observations instead of
embedding screen content. `config/redaction.yml` supplies the window-title
denylist and the sentinel self-test.

v2 (`mcp/events.py`) adds semconv attributes from
`third_party/semantic-conventions-genai`: `mcp.method.name`, `mcp.session.id`,
`gen_ai.execute_tool.name`, `gen_ai.tool.call.id` (16-hex hash),
`gen_ai.client.token.usage`, `gen_ai.provider.name`, `gen_ai.request.model`,
`gen_ai.agent.role`, usage input/output tokens, and `deskmcp.cost_units`.
`events.append_cost()`/`summary()` feed `cost.json` for multi-model splitting.

## Isolation

v1 derived resources from `SLOT=jobid*8+array_task_id` and modulo arithmetic;
that only *looked* isolated (SWARM-LITE job 2981913) and capped each job at 8
tasks. v2 sources `jobs/env.sh`, which calls `jobs/allocate.py` inside the job:
displays (100–999) and OS-assigned loopback ports are reserved with
`O_CREAT|O_EXCL` claim files under node-local `/tmp/deskmcp_claims`, holding each
port's socket until `allocation.json` (0600) and `allocation.env` are written.
The shell-safe env file exports `DISP`, `CDP_PORT`, `MCP_PORT`,
`DESKMCP_FIXTURE_PORT`, `VNC_PORT`, `WEB_PORT`, `DESKMCP_SIDECAR_PORT`,
`DESKMCP_EVAL_PORTS`, per-job `TMP`, `XDG_CACHE_HOME`, `HF_HOME`, and
`DESKMCP_CLAIM_TOKEN` (16 hex, never a credential, never printed). Stale claims
are reclaimed only when their PID is dead and they are older than the 24 h TTL;
a live or unreadable foreign claim is never stolen. `--release` in EXIT traps
removes only claims matching this run's token.

`jobs/verify_claims.py` (library helpers in `mcp/readiness.py`) is the
ownership gate: job/array id, owner PID, every claim file, the X lock PID, and
`/health` echoes of the claim token from the fixture and MCP services. Liveness
alone is not proof of ownership — a foreign process on a reused port must make
`OWNERSHIP_GATE=FAIL`. `evals/isolation_check.py` joins concurrent
`allocation.json` + `manifest.json` bundles to assert per-node display/port/TMP
uniqueness, global uniqueness of shared `$SCRATCH` paths, claim release, and no
cross-job writes; prints `ISOLATION_RESULT`.
