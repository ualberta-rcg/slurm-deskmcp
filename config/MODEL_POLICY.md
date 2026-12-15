# Model policy

Discovery is authoritative: `GET /v1/models?all=true` on Aleph returns a rich
entry per model (see `/scratch/rahimk/repos/aleph/gateway/app/gateway.py:1507`,
`_model_entry`). Capabilities come from each card's `behavior` block in
`/scratch/rahimk/repos/aleph/models/<id>/details.yaml`.

| Role | Selection rule | Endpoint |
|---|---|---|
| Planner / agent loop | `type=chat`, `capabilities.tools=true`, biggest suitable `context_window` | `/v1/chat/completions` or `/anthropic` `/v1/messages` |
| Claude Code harness | `type=chat` via `ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_MODEL` | `$GW_URL/anthropic` |
| Grounding / perception | `capabilities.vision=true`, or card under `/v1/vision/*` | `/v1/chat/completions` with `image_url`, or vision endpoints |
| Cheap narration / summarization | small `type=chat`, `reasoning` optional | `/v1/chat/completions` |
| Science | `type != chat`; use card `endpoint` + `input_map` as request schema | `/v1/science/*`, `/v1/{predict,forecast,design,dock,structure,translate}` |
| Control (v2/v3) | tools-capable always-up Aleph by default; GLM/Z.ai (`glm-5.3` from probe safe facts) when `DESKMCP_EXTERNAL_CALLS=1` and the host is probed reachable | `/v1/chat/completions` (Aleph) or `/api/anthropic/v1/messages` (Anthropic-compatible, probe-decided); separate adapters |
| Retrieval | card matching `/v1/embeddings`, `/v1/rerank` | those endpoints |
| Frontier (gated) | `config/external_providers.yml`, `enabled: false` | official Anthropic SDK only |

Routing rules:

- Prefer `scaled_up=true` and `scale_to_zero=false`; catalog membership is not
  readiness or capacity. "Features such as tools, vision and reasoning depend on
  the card/runtime" — probe a model with a tiny in-job request before an eval.
- `503 model_scaled_to_zero` / `503 model_not_ready`: follow `Retry-After` with
  a bounded deadline, then fall back to a capability-equivalent model.
- `503 insufficient_capacity`: no pod is started, do not spin.
- `400`: e.g. tools sent to a model with `supports_tools=false`.
- `401` / `404`: key rights / unknown model.
- `/v1/models` (default) is chat-only; `/anthropic/v1/models` lists always-on
  chat only; `GET /v1/capacity` is advisory.
- Aleph's local models are not expected to emit Anthropic-defined
  `computer_toolset_20260801` calls. Our own MCP tools are the contract.
- Never mix Anthropic SDK code into a file using an OpenAI-compatible SDK.
- **v2 runtime config**: `config/providers.json` entries (`id`, `kind`,
  `base_url`/`base_url_env`, `chat_path`, `api_key_env` NAME only, `enabled`,
  `always_up_only`, `cost_class`, `weight`, `roles`, `egress_verified`).
  `DESKMCP_PROVIDERS` picks the file; `DESKMCP_PROVIDER_<ID>_BASE_URL`,
  `..._CHAT_PATH`, `..._KEY_ENV`, `DESKMCP_ROLE_<ROLE>_MODEL`,
  `DESKMCP_COST_SPLIT`, `DESKMCP_EXTERNAL_CALLS`, `DESKMCP_ALWAYS_UP_ONLY` override
  at runtime. `router/providers.py:redacted_view()` exposes names/presence only.
- `router/router.py:RULES` gains `control`; `route()`/`fallback_routes()` do
  weighted cost splitting across providers, with the always-up Aleph chain as
  the fallback. `agent/loop.py` routes each step by role (`control` for tool
  calls, `perception` for image/SoM observations, `summarize` for narration)
  and writes `cost.json` with per-model tokens/latency/cost units.
  `agent/budget.py` caps `max_cost_units_per_run` (200 by default).
- External 503 without an Aleph cold-start code is a fallback, not a retry
  (`router/retry.py` `on_cluster=False`). Only public task text may leave the
  cluster (docs/APPROVAL.md, 2026-12-12 scope).

Verified examples (2026-12-12): `qwen3-235b` (tools, 131072 ctx),
`deepseek-v4-flash` (tools + reasoning), `qwen25-vl-72b` (vision, no tools),
`qwen25-vl-7b` (vision + tools), `gpt-oss-20b` / `qwen36-27b` (cheap
reasoning). 16 tools-capable models in the 193-card catalog.
