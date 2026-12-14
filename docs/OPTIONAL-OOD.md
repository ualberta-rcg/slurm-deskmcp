# Optional Open OnDemand layer (v2, not in v1)

**Conclusion from the research: OOD is not what an agent spins up.** An agent
needs a plain Slurm job; OOD is a human-facing viewing/takeover/teaching layer
that could be added later. Nothing in v1 edits `/var/www/ood` or `/etc/ood`.

## What the local OOD desktop already is

`/var/www/ood/apps/sys/desktop_expert` uses `template: "vnc"` (batch-connect),
`form.yml.erb` / `submit.yml.erb`, `template/before.sh.erb`,
`template/script.sh.erb`. VNC apps have no `view.html.erb`; `ood_core/vnc.rb`
generates `connection.yml`, TurboVNC/Xvnc, websockify `--heartbeat=30`, noVNC
1.3.0, one-time VNC passwords and a view-only `spassword`. There is no
documented co-control primitive — an agent and a human cannot both drive the
same desktop.

`template/before.sh.erb` calls `sudo /usr/local/bin/create-ice.sh`, which a
plain job does not need. The desktop is capped at 8 h by
`/var/www/ood/apps/templates/job_params`, and
`/etc/ood/config/apps/dashboard/initializers/paice_gpu_info.rb` has
`gpu_sharing_available false`, `slices_per_gpu nil`, so the OOD form cannot
request GPU shards. Slurm itself offers 3h/12h/1d/3d/7d tiers and
`shard:l40s:16` fractional GRES (syntax VERIFIED: dot notation
`gpu:l40s.2:1` / `gpu:l40s.4:1`, count always 1; see `docs/ENVIRONMENT.md`). `xfce.sh` is the useful part: its env cleanup, autostart suppression,
`helpers.rc`/`xdg-mime` Chrome defaulting and `--proxy-server` logic were
copied and trimmed into `desktop/launchers.sh`.

## Plausible v2 additions (all deferred, all need DRAC review)

1. A dev-mode "AI Desktop" OOD app cloned from `desktop_expert`, with the same
   `template: "vnc"` and no `view.html.erb`, pointing at the job's `$RUN_ROOT`
   for review of recordings and traces.
2. Human "Take control" (view-only `spassword` -> read-write switch) and
   teaching-by-capture, inspired by Grok Bot's design spec and
   `OpenAgentFleet`'s takeover/ask-a-human UX.
3. An `ood-api`-style sidecar (`/api/v1` + `/mcp` + `ood://context`) for job
   management. Note `Sweet-and-Fizzy/ood-api` explicitly has "no graphical
   desktop or VNC control" — it solves the job-side plumbing only.
4. An Appverse catalog entry (`app_type: batch-connect-VNC`, `mcp` tag).
5. Swarm orchestration (LangGraph / agent-framework) above the per-job MCP
   contract.

Any future external driver needs a transport that does not exist in v1: an
`srun`-launched stdio MCP sidecar, a per-job Unix socket under `$SCRATCH`, or
an authenticated tunnel. v1's agent loop runs **inside** the job precisely
because a login-node Claude Code session cannot reach a compute node's
loopback port. Any network exposure beyond loopback needs DRAC review.

See also OSC `ood_core/vnc.rb` and PR #5646's AI-agent policy language
(gather-only rows in `REFERENCES.md`).
