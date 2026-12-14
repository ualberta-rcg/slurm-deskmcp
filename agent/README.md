# Agent loop

`loop.py` is a provider-neutral tool-use loop over Aleph's OpenAI-compatible
`/v1/chat/completions` and the job's MCP tools. It runs **inside the Slurm job**
— a login-node client cannot reach a compute node's loopback MCP port.

```
python3 -I agent/loop.py --task "..." --mcp-url http://127.0.0.1:$MCP_PORT/mcp
python3 -I agent/loop.py --dry-run --mcp-url ...     # no key, no model calls
```

- `initialize` -> `tools/list` -> `tools.json` snapshot.
- `to_openai_tools` converts MCP `inputSchema` to OpenAI `function` tools and
  enforces the same allowlist as `mcp/server.py`.
- `Router.fallback_chain("planning")` gives capability-equivalent models;
  `router/retry.py`'s `decide()` governs bounded `Retry-After` on cold starts,
  immediate fallback on `insufficient_capacity`, and `tools_unsupported`
  handling. `models_used` is recorded in `SUMMARY.md`.
- Each tool call goes through `MCPClient.tools_call`, which writes an
  `events.jsonl` record attributed to job id, step, model and endpoint with a
  hashed observation and a redaction decision.
- `approvals.py` reads `config/permissions.yml` (deny/ask/allow) and
  `budget.py` reads `config/guardrails.yml` (50 steps, 02:00:00 walltime,
  180 s retry deadline). Side-effecting fixture actions (`save`, `csv`,
  `export_pdf`) hit the approval gate; with no interactive approver in a batch
  job, `ask` means decline. Both have `--self-test` modes.
- `provenance.py` finalizes `environment.txt` (non-secret subset only),
  `slurm.txt`, `SUMMARY.md` if absent, `redaction_audit.json` and
  `manifest.json` from the EXIT trap.

Credential rule: `TYK_KEY` is read only from the in-job environment, used as
`Authorization: Bearer <key>` (verified in
`/scratch/rahimk/repos/aleph/docs/ENDPOINTS.md`), never printed, never put on a
command line or in `--export`, never written to a trace.

No Anthropic SDK code here. The gated frontier route is an interface in
`router/router.py`; `config/external_providers.yml` is `enabled: false` and
`docs/APPROVAL.md` is NOT APPROVED. Claude Code / Claude Agent SDK against
Aleph `/anthropic` and `openai/openai-agents-python` are gather-only harness
references for a later iteration (see `REFERENCES.md`).
