# Security model

Threat model: an agent can see and drive a desktop containing untrusted content
(web pages, window titles, a11y trees, screenshots), so **prompt injection via
screen/browser content** is the primary risk. Secondary risks are credential
exposure in logs/screenshots/traces, cross-job interference, and data residency
if an external model is enabled.

## Boundaries

- **Blast radius = one Slurm job.** cgroup isolation, `--time` <= 2 h in v1,
  loopback-only listeners, per-job `$DISPLAY`, ports derived from
  `jobid*8 + array_task_id`, per-job `$SLURM_TMPDIR` subdir, own Chrome profile,
  own `$RUN_ROOT`. The desktop lives and dies with the job cgroup.
- **No system changes.** No `/var/www/ood`, `/etc/ood`, `sudo create-ice.sh`,
  package installs, or module/system config edits. The OOD desktop template is
  only read and adapted into `desktop/launchers.sh`.
- **No credentials in the agent's world.** `~/.aleph_tyk.env` is never opened
  in an agent session; `TYK_KEY` arrives as an in-job env var only when a
  provider adapter needs it, passed as a child-process env var, never on the
  `sbatch` command line or in `--export`. `set +x`, `umask 077`, 0600 logs.
  No `env` dumps, no `curl -v`, no Authorization headers in logs or traces.
  `config/redaction.yml` + sentinel self-test enforce this.
- **Tool allowlist** (`config/guardrails.yml`, mirrored in `mcp/server.py` and
  `agent/loop.py`): `desktop.*`, `browser.*`, `science.*`, `slurm.*` status-only,
  `router.*`, `alliance_docs_query`. `run_shell`/`desktop.shell` and
  `slurm.cancel_job` are denied. `COMPUTER_USE_LINUX_ENABLE_SHELL=0` when the
  Rust sidecar is added. `scancel`/`sbatch`/installs require `ask`.
- **Approvals.** Alliance draft "Using AI Agents" (Sept 2026, still `{{Draft}}`)
  checklist: confirm before file modification, software install, job
  submit/cancel; never delete data; never display/modify credentials; no
  unrelated directories; summarize actions. `config/permissions.yml` denies
  `~/.ssh`, `.env*`, `/etc/ood/config`, `/var/www/ood`, `/etc/shadow` and
  `dd`/`mkfs`/`shred`/`nc`/`socat`/`scontrol reboot|update`.
- **Network.** Only the prolog-injected whitelisted Squid proxy
  (`http://squid:3128`); `no_proxy=127.0.0.1,localhost` for CDP/MCP/fixtures.
  Phase 0 confirmed `https://example.com` is `000blocked` and Aleph returns 401
  without a key. External API host allowlist membership is UNVERIFIED.
- **Budgets.** `max_agent_steps: 50`, `max_walltime: 02:00:00`, bounded retry
  deadline 180 s; no unbounded spin on `insufficient_capacity`.

## Gate on the frontier route

`config/external_providers.yml` has `enabled: false`; `docs/APPROVAL.md` is
"NOT APPROVED". Enabling requires explicit human sign-off naming provider,
model, allowed data classes and destination, DRAC consultation on data
residency (the Sept 2026 "Using AI Agents" policy is still `{{Draft}}`), and
verification of the Squid allowlist. Only non-sensitive, already-public task
text may leave the cluster: no PII, no credentials, no unpublished research
data, **no frames or screenshots**. Aleph's "nothing leaves the cluster" is the
default; the gateway is PoC/no SLA.

## Auditing

`events.jsonl` + `manifest.json` + `redaction_audit.json` + `SUMMARY.md` +
`slurm.txt` make every action attributable to job id, step and model. The
sentinel token test runs in Phase 0, in `mcp/client.py --self-test` and in the
final provenance scan. A `LEAK` result means: do not copy the artifact out, fix
the scrubber, rerun, and record the failed run in `docs/CHANGELOG.md`.

Untrusted downloaded/extracted archives (clones, wheels, tarballs) are treated
as data: each in its own new empty directory, scripts in a different directory,
paths passed as arguments, and any Python reading them uses `-I`.
