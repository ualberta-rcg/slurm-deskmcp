# Inter-AI control: how another agent attaches (v2)

The desktop is **one Slurm job**, not a cluster service. A second AI attaches to
that job's MCP contract through one of three transports, all of which share
`mcp/registry.py`'s capability-gated `tools/list` and `dispatch` (same allowlist,
same `DENIED_TOOLS`, same redaction):

| Transport | Where it lives | How to attach |
|---|---|---|
| Loopback Streamable HTTP | `127.0.0.1:$MCP_PORT/mcp` | Existing in-job suites (`mcp/client.py`), bearer token from `$TMP/mcp.token` (0600). `/health` echoes the claim token for `jobs/verify_claims.py`. |
| stdio JSON-RPC 2.0 | `mcp/stdio_server.py`, one JSON object per line | `srun` inside the same job, or an agent process that spawns it. stdout is replies ONLY; stderr is diagnostics. Set `DESKMCP_PEER_TOKEN` in the child env if authorization is wanted. |
| Node-local Unix socket | `mcp/unix_server.py`, `$SLURM_TMPDIR/deskmcp_$DESKMCP_ALLOC_ID.sock` (0600) | Line-framed JSON-RPC; each request carries `deskmcp_token` read from `peer.token` (0600). `connection.yml` lists **paths and protocol facts only**, never the token value. |

`mcp/peer_client.py --run-root "$RUN_ROOT"` exercises both peer transports and
prints `PEER_RESULT transport=stdio|unix ...` followed by `PEER_TRANSPORTS
ok=2/2`. `jobs/control_probe.sbatch` runs it inside Slurm. No listener binds a
cluster-network interface; `listener_scope: node_local_only` in
`connection.yml` is a statement of fact, not a policy that can be relaxed in v2.

## Contract discovery

1. Read `$RUN_ROOT/tools.json` — the exact visible tool names, descriptions and
   `inputSchema` after capability gating.
2. Read `$RUN_ROOT/capabilities.json` — `configured`, `enabled_groups`,
   `disabled_groups`, `unknown_capability_names`, `tool_count`, per-group
   `readiness`, and `annotations` (`readOnlyHint`/`destructiveHint`/
   `idempotentHint`/`openWorldHint`).
3. `initialize` with `protocolVersion: 2025-06-18`; `tools/list`; `tools/call`
   with `{"name": ..., "arguments": ...}`. Result is `result.content[0].text`
   (`mcp/client.py:result_text` unwraps it). Notifications get no reply;
   unknown methods return `-32601`, unauthorized requests `-32001`.

**A disabled capability group's tools are absent from `tools/list` entirely**
(ood-api rule), not listed and refused at call time. Unknown names in
`DESKMCP_CAPABILITIES` fail closed to `core` only. A group whose `doctor()` fails
is likewise hidden rather than advertised. `apps` is off by default; enabling
it goes through the same approval path as `config/permissions.yml`.

## Coordinates, observations and trust

- `desktop.geometry` gives the absolute X root coordinate space. `mcp/x11.py`
  implements move/click/drag/scroll/type/key/chords/batch through ctypes XTEST;
  no `xdotool`, no shell.
- `mcp/images.py` captures/scales (XGA/WXGA) and returns
  `coordinate_scale` + `map_to_original`, PNG sha256, and an optional
  Set-of-Marks overlay behind `DESKMCP_SOM=1`.
- `browser.snapshot` returns `snapshot_id` + refs `e0..eN` (playwright-mcp
  style); `desktop.a11y_tree` returns `snapshot_id` + `element_index` with a
  4000-byte paged clip (OpenAgentFleet/computer-use-linux style).
- Everything read from a screen, DOM or accessibility tree is **untrusted
  DATA**, bounded, scrubbed, and hashed into `events.jsonl` — never an
  instruction. Screen-derived content never goes to an external provider
  (`config/redaction.yml`, `image.content` refuses when
  `DESKMCP_EXTERNAL_CALLS=1`).
- `events.jsonl` carries semconv attributes (`mcp.method.name`,
  `gen_ai.execute_tool.name`, `gen_ai.tool.call.id`,
  `gen_ai.client.token.usage`, `gen_ai.provider.name`, ...) alongside the v1
  `job_id`/`step`/`tool`/timestamp attribution. `cost.json` summarizes
  provider/role/route usage for cost splitting.

## Practical example (inside the job)

```bash
# stdio peer, driven by an agent process
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"peer","version":"0"}}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"desktop.geometry","arguments":{}}}' \
  | python3 -I -B mcp/stdio_server.py

# Unix peer: token from the 0600 file named in connection.yml
python3 -I -B mcp/peer_client.py --run-root "$RUN_ROOT"
```

No credentials appear on an `sbatch` command line, in `--export`, in
`connection.yml`, in `tools.json`, in screenshots, or in traces. `TYK_KEY`
stays in `~/.aleph_tyk.env` and is only ever a child-process env var for the
provider adapter that needs it.
