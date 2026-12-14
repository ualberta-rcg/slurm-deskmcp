# Science eval + provenance references

## OSWorld / OSWorld-Verified

https://github.com/xlang-ai/OSWorld (Apache-2.0), http://osworld-v1.xlang.ai/.
369 tasks (361 without 8 problematic Google Drive tasks), 134 execution-based
evaluation functions, config-driven initial state + post-processing, VMware/
VirtualBox/Docker/AWS, headless operation, `run_multienv.py` for parallel
instances; human 72.36% vs best 12.24%. The verified leaderboard ablates
**Screenshot / A11y tree / Screenshot + A11y tree / Set-of-Mark** — exactly the
AT-SPI-vs-pixel question in our tool ladder. OSWorld-Verified (2025-07-28) fixed
community examples and added AWS eval under 1 hour; OSWorld 2.0 announced.

We reuse the task schema, setup pattern and checker style, **not** the VM
harness: the Slurm job + Xvfb is the environment, and the whitelisted proxy may
not allow downloading the benchmark. v1 uses 6–8 deterministic local fixtures
with programmatic checkers.

## ScienceAgentBench / BrowserGym / WorkArena

`OSU-NLP-Group/ScienceAgentBench` (MIT, 192★): ICLR'25 data-driven scientific
discovery tasks, gather-only schema reference. `ServiceNow/BrowserGym` and
`WorkArena` (NOASSERTION): gym-style web task envs and knowledge-work suites,
unclear license -> gather only.

## Provenance contract

`/scratch/rahimk/repos/example-using-agenticai/naca-papers/PROCESS.md` is the
model: per-paper directory contract (`ocr/`, `pdf/`, `sim/`, `sbatch/`,
`results/`, `logs/`, `ai-report/`), self-contained sbatch with `module --force
purge`, `sbatch --wait` from a background shell (no polling), **keep every
failed run's log**, job-id -> outcome -> what-changed changelog, and three
independent validation bars (agreement with the paper, independent sanity
check, numerical convergence). Gotcha: `scipy-stack/2026b` requires
`StdEnv/2026`.

`/project/aip-rahimk/autonomous-researcher-v1/NOTES.md` adds the physics gates
for a real science task: baseline-match gate, residual convergence, 2-level
mesh refinement, conservation — physics-gated before prose-gated review. The
Lessen 1950 (NTRS-19930092040) known-answer case (α=1, R=5772.22 ->
c = 0.26471842+0i) is the v1 science eval.

Tracing: `open-telemetry/semantic-conventions-genai` (Apache-2.0) is the live
GenAI span convention (older `opentelemetry.io` pages are relocation stubs);
`Arize-ai/openinference` is gather-only. OpenAI Agents SDK MCP tracing provides
a ready-made "span per tool call + token usage" pattern. Attach Slurm job id,
model route, and screenshot hash to every span; aggregate JSONL/tar to avoid
many small files on Lustre.
