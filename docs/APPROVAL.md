# Approval gate: external frontier models

**Status: NOT APPROVED. `config/external_providers.yml` is `enabled: false`.**

Aleph is hosted on-cluster ("nothing leaves the cluster"), covers 193 model
cards including science and vision endpoints, and has no Claude-class model.
Some tasks may need a bigger frontier model; that route exists as an interface
only.

Before enabling, all of the following are required:

1. **Written human sign-off** naming provider, model, allowed data classes, and
   the exact destination host. Record it here with a date and the deciding
   person's role (no PII needed in this file).
2. **DRAC / Alliance support consultation** about external-model use and data
   residency. The Alliance "Using AI Agents" policy (Sept 2026) is a `{{Draft}}`
   and "topic is still under review"; consult before treating it as settled.
3. **Egress verification**: compute nodes have only a whitelisted Squid proxy.
   Verify the destination is on that allowlist. If not, no off-cluster model.
4. **Data policy**: only non-sensitive, already-public task text may leave the
   cluster. No credentials, PII, unpublished research data, screenshots or
   screen recordings. Screen-derived content stays in `$SCRATCH`.
5. **Implementation**: official Anthropic SDK (`anthropic`), `claude-opus-5-5`,
   adaptive thinking, streaming for long runs; compute stays inside the Vulcan
   Slurm job. Managed Agents are out (Anthropic-hosted sandbox), as are
   Anthropic server-side features a gateway cannot emulate.

## 2026-12-12 authorization: Z.ai / GLM control route (scoped)

The user authorized enabling **Z.ai / GLM** for real calls on 2026-12-12 with a
narrow scope: **public, non-sensitive task text only**. This is not the frontier
Claude approval above — `config/external_providers.yml` stays `enabled: false`
and `Router.select_frontier()` still returns `None`.

- Allowed: task text that is already public (e.g. "find items on the fixture
  mirror"), model names, token/latency accounting.
- Forbidden: credentials, PII, unpublished research data, screenshots, frames,
  DOM/screen/a11y-derived text, or any other screen-derived content.
  `mcp/images.py:content()` refuses with `EXTERNAL_SCREEN_CONTENT_FORBIDDEN`
  when `DESKMCP_EXTERNAL_CALLS=1`; `config/redaction.yml` keeps
  `frames_to_external_provider: false`.
- Gating: `DESKMCP_EXTERNAL_CALLS=1`, `provider.egress_verified=true` from
  `jobs/provider_probe.sbatch`, and an `api_key_env` NAME in
  `config/providers.json`. Credentials are never read by an agent session, never
  on an `sbatch` line/`--export`, never printed; a job may pass one only as a
  child-process env var for the matching adapter.
- **DRAC / Alliance support consultation about external-model use and data
  residency remains outstanding.** Until it is recorded, this scope is the
  ceiling; the Claude frontier route is untouched.
- `/anthropic` and `/v1` stay separate adapters
  (`router/adapters/anthropic_compat.py`, `openai_compat.py`). The GLM API shape
  is decided by an in-job status-only probe, not guessed from the
  `ANTHROPIC_*` env names.

## 2026-12-14 note: z.ai opened, GLM control route live

The user opened up Z.ai egress and pointed at `~/.claude/settings.json.zai.max`
as the key source. The in-job status-only probe (3036021) measured
`https://api.z.ai` reachable: `anthropic=401 openai=200`, so the adapter shape
`anthropic_compat` and `chat_path=/api/anthropic/v1/messages` were **decided by
observed status codes, not guessed** from `ANTHROPIC_*` env names. Model NAME
comes from probe safe facts (`MODEL_FACT_GATE=PASS`). Evidence markers:
`EGRESS_GATE`, `EXTERNAL_RESULT`, `COST_RESULT`.

- Unchanged: only public/non-sensitive task text may leave the cluster; no
  screenshots, frames, DOM/a11y/screen-derived text, credentials or PII.
  `config/external_providers.yml` stays `enabled: false`;
  `Router.select_frontier()` still returns `None`. `/anthropic` and `/v1` stay
  separate adapters.
- `ANTHROPIC_AUTH_TOKEN` is read IN-JOB by `jobs/zai_child.py` and passed only
  as a child-process env var via `deskmcp_with_external_keys()`; the settings
  file is never opened by an agent session and no key-shaped string reaches
  logs, traces or provenance. `config/permissions.yml deny.paths` includes
  `~/.claude/settings.json.zai*`.
- **DRAC / Alliance support consultation about external-model use and data
  residency remains outstanding.** This scoped authorization is still the
  ceiling.
- The v3 prefix rename (`ADESK_EXTERNAL_CALLS` → `DESKMCP_EXTERNAL_CALLS`) is
  a name update, not a scope change; the 2026-12-12 row below is kept verbatim.

## Sign-off record

| Date | Role | Provider / model | Data classes | Destination | Notes |
|---|---|---|---|---|---|
| 2026-12-12 | cluster owner (user) | Z.ai / GLM (`control` role) | public, non-sensitive task text only | host decided by `jobs/provider_probe.sbatch` (not guessed) | DRAC consultation outstanding; no screen-derived content; Claude frontier flag remains off |
| 2026-12-14 | cluster owner (user) | Z.ai / GLM (`glm-5.3`, `control` role) | public, non-sensitive task text only | `https://api.z.ai/api/anthropic/v1/messages` (probe-decided, 3036021) | Egress opened and verified in-job; real calls in 3036229 / 3036234; DRAC consultation still outstanding; frontier flag remains off |
