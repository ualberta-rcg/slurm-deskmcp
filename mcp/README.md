# MCP sidecar

`contract.md` is the public surface. This directory implements the v1
client-side answer to "Aleph's local models won't emit Anthropic-defined
computer toolsets": MCP `tools/list` + `tools/call` over loopback-only
Streamable HTTP.

| File | Role |
|---|---|
| `server.py` | stdlib `ThreadingHTTPServer` on `127.0.0.1:$MCP_PORT`, JSON-RPC POST `/mcp` (`initialize`, `tools/list`, `tools/call`), `/health`, optional Bearer token from a 0600 file. Writes `tools.json` into `$RUN_ROOT`. |
| `client.py` | loopback-only MCP client; `tools_call` appends the sanitized `events.jsonl` record. `--self-test` verifies the sentinel redaction + attribution schema. |
| `smoke.py` | Zero-model smoke: `tools/list` plus 10 `tools/call`s including a `run_shell` denial check. |

Tool ladder implemented now:

- `browser.*` — CDP `/json/list|new|activate|close` and the loopback fixture's
  `/state` + `/action` connector (`browser.fixture_get`, `browser.fixture_action`).
  This is the preferred tier: no pixels, no injection of screen content.
- `desktop.*` — `import` screenshots (returns path + sha256, not the image),
  `wmctrl`/`xprop` EWMH windows, a11y-tree availability, and `xdotool`
  click/type/key/scroll. On the current compute image `xdotool`/`wmctrl` are
  MISSING, so those tools return a structured `TOOL_UNAVAILABLE` with a hint —
  an honest fallback signal, not a silent failure.
- `slurm.*` — `sacct`/`squeue` read-only, fixed argv, no shell.
- `router.*` — capability index/selection from `$RUN_ROOT/catalog.json`.
- `alliance_docs_query` — credential-free on-cluster docs RAG.

`run_shell`, `desktop.shell` and `slurm.cancel_job` are denied in both
`server.py` and `agent/loop.py` before dispatch. Both `scrub()` credential
shapes before logging, dispatching or returning; `events.jsonl` stores a
sha256 of the observation instead of screen content. No non-loopback listener,
no `shell=True`, no unbounded subprocess output.

The Rust `agent-sh/computer-use-linux` sidecar (`computer-use-linux mcp`,
`--listen 127.0.0.1:<port>`, `doctor | jq .readiness`,
`COMPUTER_USE_LINUX_ENABLE_SHELL=0`) and the `hrrrsn/mcp-vnc` RFB prototype
remain on the clone shortlist; they are NOT installed or verified yet. Those
would replace the raw `desktop.*` implementations with XTEST/EWMH/AT-SPI and
RFB control respectively, without changing `contract.md`.
