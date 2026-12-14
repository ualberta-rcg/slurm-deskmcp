# Skills (planned adoption, not installed yet)

Target: the 3 core Alliance skills plus `find-skills`/`agent-browser` and the
science skills from `drac-agent-skills` (3 core Alliance + 10 community science
skills), which are already checked out under `/scratch/rahimk/repos/`. Install
inside `salloc` / a job, never on the login node:

```bash
DISABLE_TELEMETRY=1 npx skills add <pack>          # check /audits first
agent-browser skills get core
```

Rules before adopting anything from skills.sh: check the `/audits` security
audits, pin the exact skill, inspect it, and remember skills.sh's own warning
("we cannot guarantee the quality or security of every skill listed"). No skill
gets to read credentials, no skill is installed by the agent loop, and no
telemetry is enabled. Any adopted skill is referenced from here with its pinned
version and upstream URL in `REFERENCES.md`.

Status: **no skills installed in this repo yet.** The current v1 path uses the
MCP tool contract directly; skills are an ergonomics layer for a swarm worker,
not a dependency of the desktop job.
