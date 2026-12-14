# Multi-model router

Capability registry, not guesswork. All three modules are Python standard
library only and must run **inside the Slurm job** (never on the login node):

```bash
python3 -I router/catalog.py --out "$RUN_ROOT/catalog.json"
python3 -I router/router.py --catalog "$RUN_ROOT/catalog.json" --role planning
python3 -I router/retry.py --self-test
python3 -I router/router.py --self-test
python3 -I mcp/client.py --self-test
```

| File | Job |
|---|---|
| `catalog.py` | `GET /v1/models?all=true`, sanitize to the documented `_model_entry` fields, build `capabilities -> models` index. |
| `router.py` | `select(role, capability, budget)` + `fallback_chain(role)` + `endpoint_for(entry)`; `select_frontier()` returns `None` unless sign-off flips the toggle. |
| `retry.py` | Pure `RetryDecision` mapper + bounded `call_with_fallback`. |

Design rules:

- `TYK_KEY` comes from the in-job environment only. This code never opens
  `~/.aleph_tyk.env`, never prints the key or Authorization headers, and never
  writes the key into `catalog.json` / `events.jsonl`.
- Catalog membership is distinct from readiness: `ready`, `scaled_up`,
  `replicas`, `scaling.scale_to_zero` and cold-start estimates are preserved and
  used for ranking, not for filtering out models.
- `input_map` / `endpoints.primary` describe the science and vision request
  schemas; `endpoint_for()` returns them instead of inventing a schema.
- Role mapping: planning/long-context -> tools-capable LLM with a large
  `context_window`; perception/grounding -> vision-capable model (or a local VLM
  on a fractional GPU shard later); cheap summarization -> small tools model;
  science -> `/v1/science/*` cards; browser/desktop actions -> **no model**, the
  client-side MCP tools own those.
- Aleph's local models are not expected to emit Anthropic-defined
  `computer_toolset_20260801` tool calls, and whether `/anthropic` forwards
  client-defined toolsets/beta headers is UNVERIFIED. The MCP tool contract is
  the client-side answer either way.

**Gated frontier route.** `config/external_providers.yml` has `enabled: false`.
`router.select_frontier()` is an interface that returns `None` while disabled;
enabling it requires `docs/APPROVAL.md` sign-off (provider, model, data classes,
destination), DRAC consultation on data residency, and a verified Squid
destination allowlist. No Anthropic SDK code lives in this directory; that
belongs in a `router/providers/` adapter added only after approval. Frames and
screenshots never go to an external provider.

Verified examples from the model cards: `qwen3-235b` (tools, 131072 ctx),
`deepseek-v4-flash` (tools + reasoning), `qwen25-vl-72b` (vision, **no tools**),
`qwen25-vl-7b` (vision + tools), `gpt-oss-20b`/`qwen36-27b` (cheap reasoning).

Verified by `jobs/router_probe.sbatch` (2982533): four role selections from the
live catalog and three distinct successful Aleph model calls, with the frontier
route `None`. Fractional-GPU GRES syntax is also settled (dot notation).
Unverified: `/anthropic` toolset/beta forwarding, external API host allowlist
membership.
