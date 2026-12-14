# Staged sidecars and hybrid adoption (v2)

Decision: **hybrid**. Pinned clones are the *specification* for tool surfaces;
staged sidecars are attempted where reachable; `mcp/x11.py` (ctypes XTEST),
`mcp/browser.py` (stdlib CDP) and `mcp/a11y.py` (AT-SPI) are the authoritative
fallback. See `references/competitor-patterns.md` for the full
adopt/adapt/reject matrix and `third_party/CLONES.md` for commit pins.

| Clone (pinned) | Pattern adopted → our file | Staged attempt | Expected on Vulcan |
|---|---|---|---|
| `computer-use-linux` (`6a1dc07`) | 24-tool naming, `ToolAnnotations`, `snapshot_id`/`element_index`, `run_batch`, `doctor` → `mcp/registry.py`, `mcp/events.py`, `mcp/capabilities.py` | Release binary only if checksum-verified and within the Squid allowlist; `COMPUTER_USE_LINUX_ENABLE_SHELL=0`, token from a **file** | no checksummed release staged → `SIDECAR_DOCTOR computer-use-linux=unavailable`; ctypes XTEST is the real backend |
| `playwright-mcp` (`0b105c5`) | `browser_snapshot` refs, `--cdp-endpoint`, `--caps` → `mcp/browser.py` | `nodejs/24.22.3` + `npm ci` from the staged clone | `registry.npmjs.org` was 000 in `jobs/host_probe.sbatch`; expected logged failure, our CDP ladder is the real backend |
| `mcp-vnc` (`1681419`) | 6 RFB tools → `mcp/contract.md` namespace table | stdio `dist/index.js` against the allocated `VNC_PORT` (`jobs/vnc_proto.sbatch`) | zero-change RFB probe; submission previously blocked by permission denial, not by code |
| `OpenAgentFleet` (`961d7a0`) | WebP frame + 4000-byte AT-SPI clip + SoM + closed action vocabulary → `mcp/images.py`, `mcp/a11y.py`, `mcp/registry.py` | gather/spec only | not a substrate |
| `ood-api` (`ba0b1d2`) | capability groups left out of `tools/list`, fail-closed settings → `mcp/registry.py` | gather/spec only; no `ood://context` resource in v2 | advisory context lives in `connection.yml`/`capabilities.json` |
| `OSWorld` (`10f830d`) | `observation_type` ablation, execution-based checkers → `evals/run_suite.py`, `evals/apps_checkers.py` | eval only | never its VMware/Docker harness |
| `claude-quickstarts` (`e8af19b`) | XGA/WXGA scaling, DOM scripts, trajectory pruning → `mcp/images.py`, `mcp/browser.py` | gather/spec only | not a substrate |
| `semantic-conventions-genai` (`203e363`) | `mcp.method.name`, `gen_ai.execute_tool.name`, token metrics → `mcp/events.py`, `cost.json` | gather/spec only | attribute names only |

`jobs/sidecars.sbatch` copies pinned clone directories into the job's
`$SLURM_TMPDIR` (node-local, per-job), verifies module versions with
`module spider`, tries each sidecar with bounded timeouts, and records
`SIDECAR_DOCTOR` lines plus `SIDECAR_RESULT`. **npm/crates 000 is an expected,
logged failure**, not a relaxed gate: the job still requires the stdlib control
layer's `CAPABILITIES_RESULT` and `PEER_RESULT` round trips to pass. Clones are
never modified in place; adapters live in `mcp/`, `desktop/`, `agent/`,
`router/`. No credentials, no `set -x`, no `env`/header dumps.
