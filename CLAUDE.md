# CLAUDE.md — slurm-deskmcp

Project-local rules for agent sessions working in this directory. Organization
cluster policy (`/etc/claude-code/CLAUDE.md`) and the Alliance skills
(`alliance-slurm`, `alliance-cvmfs`, `alliance-docs`) take precedence.

## Repo / git notes

- This checkout is the **slurm-deskmcp** repo:
  `git@slurm-deskmcp:ualberta-rcg/slurm-deskmcp.git` (GitHub). On 2026-12-14
  the checkout moved to `/project/aip-rahimk/slurm-deskmcp` with a
  `DESKMCP_` / `deskmcp-` prefix rename. A compatibility symlink remains at
  `/project/aip-rahimk/agent-desktop-ood` for the harness cwd and the
  `~/projects/aip-rahimk/...` alias; it is a checkout-only bridge, not a
  scratch bridge. No symlink exists at the old scratch root.
- The `slurm-deskmcp` SSH host alias in `~/.ssh/config` routes to
  `github.com` with the per-repo key `~/.ssh/id_ed25519_slurm_deskmcp`
  (`IdentitiesOnly yes`). One key per repo; never reuse or overwrite another
  repo's key or config entry. Never print, copy or commit a private key — the
  public half is the only shareable part.
- `.gitignore` must keep excluding credentials, `.claude/`, `third_party/*/`
  clones, `runs/*` and media. Run artifacts live on `$SCRATCH`; only small
  cleaned docs/code get committed. **Commit by default after each verified
  change/run and push to the single default branch `main` as part of that
  default** — no topic branches or PRs. Audit for PII/credentials before
  staging; `docs/CHANGELOG.md` is the durable ledger.
- `~/.claude/settings.json.zai.max` holds the Z.ai/GLM key and is never opened
  by an agent session. `jobs/zai_child.py` reads it IN-JOB and passes
  `ANTHROPIC_AUTH_TOKEN` only as a child-process env var through
  `deskmcp_with_external_keys()` in `jobs/env.sh`; no key on argv / `--export`,
  no `set -x`, no env/header dumps, no key-shaped strings in artifacts.
  Sentinel redaction self-test is mandatory. DRAC/Alliance consultation on
  external-model data residency remains outstanding; the Claude frontier flag
  in `config/external_providers.yml` stays off.

## Cluster rules (non-negotiable)

- Never run heavy work on the login node: no Python, no compiles, no `pip
  install`, no `cargo build`, no image builds. Submit through Slurm or use
  `salloc` first.
- Job scripts start with `#!/bin/bash` (Lua plugin checks it). Always set
  `--account`, `--time`, `--mem`, `--cpus-per-task`. Never set `--partition`.
- Verify module versions with `module spider` and GPU types with
  `sinfo -h -o "%G" --Node | sort -u` before writing flags. Default `--mem`
  (500M), `--time` (60 min) and `--cpus-per-task` (1) will burn you.
- Fractional GPU syntax is currently unresolved: org policy says
  `--gres=gpu:l40s:<2|3|4>:1`, the installed `alliance-slurm` skill says
  dot notation `gpu:l40s.4:1`, and `autonomous-researcher-v1` used `l40s.2:1`.
  Settled by a Phase 0.5 probe; do not guess it.
- All job I/O to `$SCRATCH/slurm-deskmcp/`; use `$SLURM_TMPDIR` for
  I/O-intensive scratch; only cleaned small results in `/project`.
  Override `HF_HOME` and `XDG_CACHE_HOME` to `$SCRATCH`.
- Compute nodes have only a whitelisted Squid proxy. Use HTTPS git URLs; stage
  wheels/tarballs first. `no_proxy=127.0.0.1,localhost` for loopback services.
- Do not read credentials (`.env` files, SSH keys, tokens, histories). Do not
  enumerate users or collect PII. Do not enter other users' directories.
- No `sleep` loops inside job scripts; no tight polling. Use `sbatch --wait`
  from a background shell for a single completion notification.

## Project rules

- **Do not modify `/var/www/ood`, `/etc/ood`, or any system config in v1.**
  `desktop/` adapts the OOD XFCE launcher by copying and trimming, not editing.
- `TYK_KEY` stays in `~/.aleph_tyk.env`. We never open or inspect that file in an
  agent session; a job may source it at runtime, passing it only as a child
  process env var. No key on an `sbatch` command line or `--export`, no `set -x`,
  no `env`/header dumps, no key-shaped strings in logs, screenshots, traces or
  `connection.yml`. Sentinel redaction self-test is mandatory in probes.
- `config/external_providers.yml` is `enabled: false`. Enabling an external
  frontier model requires `docs/APPROVAL.md` sign-off and DRAC consultation.
- Keep `/anthropic` and `/v1` as separate adapters; never retro-fit Anthropic
  SDK calls into an OpenAI-compatible provider file.
- Provenance follows
  `/scratch/rahimk/repos/example-using-agenticai/naca-papers/PROCESS.md`:
  every failed run's log is kept, `job id -> outcome -> what changed` changelog,
  "a green exit code is not a result", three independent validation bars for
  science tasks.
- **Default workflow:** commits are the norm, not an exception. Append one
  `docs/CHANGELOG.md` row (`job id -> outcome -> what changed`) before each
  commit — one per job/run AND one per committed code/docs change with a `—`
  job id — then commit the cleaned docs/code and push `main`. Before staging,
  run the scoped PII/credential audit (no credential files opened, no
  whole-filesystem scan); keep failed logs, keep `.gitignore` hygiene, and end
  commit messages with `Co-Authored-By: Claude Code <noreply@anthropic.com>`.
- Add gathered (non-cloned) references to `REFERENCES.md` and `references/`;
  pin actual clones by commit in `third_party/CLONES.md`.
