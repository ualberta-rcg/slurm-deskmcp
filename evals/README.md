# Evals

Two bars: deterministic **OSWorld-Verified-style local fixtures** with
programmatic checkers (no LLM judge), and one real **science task** with physics
gates. OSWorld's config-driven task schema + execution-based evaluator pattern
inspired `tasks/*.json` and `checkers.py`, but its VMware/VirtualBox/Docker
harness is deliberately NOT used — the Slurm job + Xvfb is the environment.

```bash
sbatch --wait jobs/run_eval.sbatch            # self-tests + 8 fixtures
sbatch --array=0-3 jobs/swarm_lite.sbatch    # four isolated desktops
```

| File | Purpose |
|---|---|
| `tasks/*.json` | 8 config-driven tasks (title, click, type+submit, save, PDF text, CSV value, reset, DOM/a11y markers). |
| `fixtures/server.py` | Loopback HTML fixture + `/state` + `/action` connector endpoint; state stays in one 0600 JSON per task run dir. |
| `checkers.py` | `check(task, run_dir)` -> `{id, passed, reason, walltime_hint}`; `--self-test` covers a pass and a fail. |
| `run_suite.py` | One short-lived server per task in its own subdir; replays `setup` actions over the same connector the MCP `browser.fixture_action` tool uses; writes `results/summary.json`. |
| `science/lessen-1950/` | Spec for the real science task (not implemented yet). |

Tool ladder mapping: `browser.fixture_get`/`fixture_action` and DOM markers are
the connector/CDP tier; `desktop.screenshot`/`desktop.click` are the pixel tier
and are only counted in the ablation. `run_suite.py` reads `events.jsonl` (if an
agent loop ran) for success @50 steps, steps-to-success, tool calls, and the
pixel-vs-structured grounding ratio — the OSWorld-style modality ablation.

SWARM-LITE: `sbatch --array=0-3` gives each worker its own Slurm job step, X
display, `$SLURM_TMPDIR` subdir, Chrome profile and MCP endpoint, with no shared
writes. Aggregation is an append-only manifest join, not a shared desktop.

Unverified / not claimed: the Lessen 1950 science run, agent-driven replay (the
suite currently replays `setup` deterministically), and any external benchmark
download through the Squid allowlist.
