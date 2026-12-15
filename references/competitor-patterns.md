# Competitor patterns: adopt / adapt / reject (v2, 2026-12-12)

Extends `REFERENCES.md` §1–§4; it does not duplicate those rows. "Verified"
means a pinned clone or an in-job probe confirmed the surface; "gather-only"
means the docs/README were read but the code was not run on Vulcan. Pins are in
`third_party/CLONES.md`. The per-sidecar staging map is `mcp/sidecars.md`.

| Source | Surface | Status | Decision → v2 file |
|---|---|---|---|
| Grok Bot (xAI docs) | connector-first ladder, one X display per agent, Auto Review, "A Bot has no account or credentials of its own", only-own-messages-as-instructions | gather-only (closed, US-only) | **adopt as guardrail wording** → `config/guardrails.yml`, `agent/loop.py` SYSTEM_PROMPT, `docs/SECURITY.md`; **reject as substrate** |
| `computer-use-linux` `6a1dc07` | 24 `#[tool]` defs, `ToolAnnotations`, `snapshot_id`/`element_index`, `run_batch`, `doctor` JSON, `MCP_TOKEN_FILE`, `ENABLE_SHELL=0` | verified (clone); release binary **unverified** through Squid | **adopt as the tool spec** → `mcp/registry.py`, `mcp/x11.py`, `mcp/capabilities.py`, `mcp/events.py`; staged binary only with a checksum (`jobs/sidecars.sbatch`) |
| `mcp-vnc` `1681419` | 6 RFB tools, stdio only, `VNC_HOST/PORT/PASSWORD`, Node >= 22 | verified (clone source); exact tool names from `tools/list` still gather-only | **adopt for the zero-change RFB probe** → `jobs/vnc_proto.sbatch`, `mcp/contract.md` |
| `playwright-mcp` `0b105c5` | `browser_snapshot` refs, `--cdp-endpoint`, `--caps`, `--snapshot-boxes`, `mouse_*_xy` | verified (clone README); local `src/` registry gather-only | **adapt** → `mcp/browser.py` stdlib CDP snapshot-with-refs; sidecar attempted only if npm reachable |
| `OpenAgentFleet` `961d7a0` | WebP frame + 4000-byte AT-SPI clip + SoM badges + perceptual-hash stall guard, 32-action vocabulary, `ask_human` | verified (clone); model-dependence of SoM from OSWorld ablation | **adapt** → `mcp/images.py`, `mcp/a11y.py`, bounded observations, `DESKMCP_SOM=1` per-provider flag, closed tool vocabulary in `mcp/registry.py` |
| `ood-api` `ba0b1d2` | capability groups left out of `tools/list` rather than listed-and-refused, fail-closed settings, `ood://context`, `bin/mcp-stdio` | verified (clone) | **adopt** → `mcp/registry.py` gating and `capabilities.json`; **reject** `ood://context` resource (advisory `connection.yml` only) and its PUN/`/etc/ood` plumbing |
| `OSWorld` `10f830d` | `observation_type` = screenshot / a11y_tree / screenshot_a11y_tree / som, execution-based checkers, per-step PNG trajectory | verified (clone, schema only) | **adapt** → observation ablation in `evals/run_suite.py`, checkers in `evals/apps_checkers.py`; **reject** VMware/Docker harness |
| `claude-quickstarts` `e8af19b` | XGA/WXGA scaling in tools, `coordinate_scaling.py`, DOM scripts, trajectory pruning | verified (clone) | **adopt** → `mcp/images.py` presets/coordinate mapping, `mcp/browser.py` DOM expression |
| `semantic-conventions-genai` `203e363` | `gen_ai.execute_tool` / `mcp.client` spans, `mcp.method.name`, `_meta`, token metrics | verified (clone); exact stability gather-only | **adopt attribute names** → `mcp/events.py`, `cost.json`, `mcp/client.py` decorate pass |
| bytebot (archived), `trycua/cua` (FSL-1.1-MIT), `UI-TARS-desktop` (archived), `bytebot`/Selkies containers | VM/container substrates, multi-service web desktops | gather-only | **reject as substrate** — one Slurm job with node-local Xvfb/XFCE is the unit of isolation |
| Anthropic computer-use tool / browser-use SDK | 17-member `computer_toolset_20260801`, `BetaAbstractBrowserToolset20260801` driver, approval callables | gather-only (docs) | **reject for v2 backends** (local Aleph models won't emit these calls); approval-callable idea already in `agent/approvals.py` |

## What the matrix changed in the implementation

- **Collision-proof allocation** was our own design (no competitor had Slurm
  node-local display/port claims with ownership-verified liveness):
  `jobs/allocate.py`, `jobs/verify_claims.py`, `evals/isolation_check.py`.
- **Three transports, no network listener**: stdio + node-local Unix socket +
  existing loopback `/mcp`, all sharing `mcp/registry.py`
  (`docs/INTER_AGENT.md`). This is an adaptation of `ood-api`'s `bin/mcp-stdio`
  and `computer-use-linux`'s stdio mode, with `mcp-vnc`/Grok's stdio patterns as
  corroboration.
- **Doctor-style readiness** copied as a *pattern*, implemented with stdlib
  probes (`mcp/x11.py:doctor`, `mcp/browser.py:doctor`, `mcp/a11y.py:doctor`,
  `mcp/images.py:doctor`, `mcp/apps.py:doctor`) rather than a Rust CLI.
- **Prompt-injection and secret hygiene** kept as guardrails, not as
  competitor substrate: untrusted DATA fencing, 0600 token files, sentinel
  redaction self-test, no external screen content.
