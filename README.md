# Agent Desktop System (Vulcan)

A science-ready desktop capability for AI agents on the Vulcan HPC cluster: one
Slurm job gives an agent a collision-proof allocated XFCE desktop, a headful
browser with CDP, a 41-tool capability-gated MCP control layer (mouse/keyboard,
window activation and geometry, images with coordinate mapping/SoM, AT-SPI,
allowlisted apps, DOM snapshots-with-refs), stdio + node-local Unix transports
for other AIs, runtime-configurable multi-model routing, and a recorded/traced
provenance bundle.

**Open OnDemand is not what an agent spins up.** Execution is a plain Slurm job;
OOD is an optional human viewing/takeover layer for later (see
`docs/OPTIONAL-OOD.md`).

## Status

v2 working end-to-end on CPU jobs; optional pieces remain. See
`docs/ARCHITECTURE.md`, `docs/RUNBOOK.md`, `docs/ENVIRONMENT.md` and
`docs/CHANGELOG.md` for the verified ledger (`job id -> outcome -> what
changed`).

**v1 verified through Slurm:** Phase 0 (2980590), 8 pinned clones (2980919),
Phase 0.5 desktop stack incl. Chrome/CDP and x11grab (2981435), six stdlib
self-tests + 8/8 checker-driven fixtures (2981455, 2981681), the real desktop
job with a live 108-model Aleph catalog, 18 MCP tools, `SMOKE_RESULT ok=10/10`,
`DRY_RUN=OK` and CLEAN provenance (2981634, 2981885), SWARM-LITE four-way array
isolation (2981913), the live Aleph agent loop (2982274), ≥3 capability-routed
models (2982533) and the four physics gates on the Lessen 1950 known-answer
case (2982519). Fractional-GPU dot notation was settled by `--test-only` probes
and the real half-L40S allocation (2981079).

**v2 verified through Slurm:** collision-proof allocator with 8-way concurrent
claims and ownership gates (2984255), isolation join over 25 runs (2984489),
the 6/6 control probe + peer transports (2984876, 2986141), 18/18 extra gates
with real headful Amazon readback (2984233), runtime provider config and
five-model cost split (2985534, 2986134, 2985970), and the full app drive
(2986211): real XTEST typing into xterm, gnuplot + scipy-stack matplotlib plots,
Chrome plot readback, image perception, ffmpeg frames, capability-gated
`tools/list`, stdio/Unix peers, `APPS_RESULT ok=8/8`, `PROVENANCE=done files=48
redaction=CLEAN`. Concurrency acceptance (array 2986693 tasks 0–7 plus
2986694/2986695/2986696, aggregator 2986697): `ISOLATION_RESULT ok=11/11
conflicts=0 unreleased=0 cross_job_writes=0 manifests=11
REDACTION_SELF_TEST=CLEAN`, all suites green, all array tasks COMPLETED. A
follow-up app drive (2986741) added a hard `ARTIFACT_GATE=PASS files=5`; the
science rerun (2986758) kept `SCIENCE_GATES` 4/4 at α=1.02056.

**Honest negatives, kept in the logs:** the Z.ai/GLM API host is not on the
compute-node Squid allowlist (`PROVIDER_REACH ... status=unreachable`, 2985534),
so external calls were never made and the always-up Aleph models carry the cost
split (`providers=1`, five distinct models). The three optional Rust/Node
sidecars could not be staged/built behind Squid (2985965); the stdlib
ctypes XTEST/CDP/AT-SPI fallback was re-tested as authoritative. Live Amazon is
sometimes Squid-503 for curl while Chrome's DOM readback succeeds; both are
reported rather than faked. `config/external_providers.yml` stays
`enabled: false`; DRAC consultation on general external-model use is
outstanding, and GLM's authorization ceiling is public/non-sensitive task text
only (no screen-derived content off-cluster).

**Still to exercise:** the zero-change `mcp-vnc` RFB prototype
(`jobs/vnc_proto.sbatch`) has not been submitted; `/anthropic` toolset/beta
header forwarding, OOD dev app, Appverse, takeover/teaching and swarm
orchestration remain v1 deferrals.

## Quickstart

```bash
cd /project/aip-rahimk/agent-desktop-ood
mkdir -p $SCRATCH/agent-desktop/{logs,runs,cache,images}
sbatch --wait jobs/phase0.sbatch       # verification only, ~15 min, CPU-only
sbatch --wait jobs/clone_refs.sbatch   # shallow HTTPS clones into third_party/
sbatch --wait jobs/allocator_probe.sbatch  # atomic claims + ownership gate
sbatch --wait jobs/desktop.sbatch      # real desktop + MCP contract smoke
sbatch --wait jobs/extra_tests.sbatch  # 18 hard gates + headful Chrome browse
sbatch --wait jobs/control_probe.sbatch # XTEST/images/a11y/semconv/peers
sbatch --wait jobs/provider_probe.sbatch # status-only GLM egress, no guessing
sbatch --wait jobs/cost.sbatch         # real public-text calls, cost.json
sbatch --wait jobs/drive_apps.sbatch   # launch & USE Chrome and CVMFS apps
sbatch --wait jobs/run_eval.sbatch     # six self-tests + 8 fixtures
ADESK_SCIENCE_ALPHA=1.02056 ADESK_SCIENCE_REFERENCE=0.26400074 \
  sbatch --wait jobs/science.sbatch   # four physics gates at the critical point
```

Concurrency acceptance: submit `sbatch --array=0-7 jobs/drive_apps.sbatch`
plus `desktop`, `extra_tests` and `run_eval` jobs, then an
`ADESK_ISOLATION_SINCE=<epoch>` `jobs/isolation_check.sbatch` with
`--dependency=afterany:...` (see `docs/RUNBOOK.md` §2b and §4c).

All heavy work goes through Slurm. Never run Python, compile code, or `pip
install` on the login node. All run I/O lives under `$SCRATCH/agent-desktop/`;
`$SLURM_TMPDIR` holds the claims, display, Chrome profile and in-progress
frames; only small cleaned results are promoted into this project directory.

## Layout

| Path | Purpose |
|---|---|
| `REFERENCES.md`, `references/` | the gather catalog + competitor adopt/adapt/reject matrix |
| `jobs/` | sbatch scripts, in-job launcher, allocator, ownership/cost probes |
| `desktop/` | trimmed XFCE/Chrome launchers (adapted from the OOD template, never editing it) |
| `mcp/` | 41-tool capability-gated registry, ctypes XTEST/CDP/AT-SPI, images/apps, stdio/Unix/loopback transports, contract |
| `router/` | conf+env providers, separate OpenAI/Anthropic-compatible adapters, always-up catalog, role/cost router |
| `agent/` | agent loop, budgets, approval hooks, provenance |
| `config/` | guardrails, permissions, redaction, runtime providers, external-provider gate |
| `evals/` | deterministic local fixtures, app checkers, isolation join, one real science task |
| `container/` | SIF pulls/defs for later; v2 needs no image build |
| `third_party/` | the few pinned clones |
| `docs/` | architecture, environment ledger, runbook, inter-AI transport, approval, provenance, security |

## Rules that matter here

- Slurm: always `--account`, `--time`, `--mem`, `--cpus-per-task`; never
  `--partition` (Lua auto-routing); verify modules with `module spider`, GPU
  names with `sinfo -h -o "%G" --Node | sort -u`.
- No changes to `/var/www/ood`, `/etc/ood` or any system config.
- Never display, copy, log, screenshot or transmit `TYK_KEY` or any credential;
  `~/.aleph_tyk.env` is only sourced inside a job when needed, as a child
  process env var. Provider config stores env var **names**, never values.
- External frontier models are **disabled by default** and need
  `docs/APPROVAL.md` sign-off; no screen-derived content leaves the cluster.
- `mcp/registry.py` is the one tool vocabulary: disabled capability groups are
  absent from `tools/list`, unknown names fail closed, `DENIED_TOOLS` stay denied.
