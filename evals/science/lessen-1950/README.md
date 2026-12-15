# Science task spec: Lessen 1950 known-answer case

Status: **implemented and run; physics verified at the critical point, the
documented α=1 baseline does NOT match.** This is the one real science task for
v1; fixtures alone are not science. Solver: `solve.py`, job:
`jobs/science.sbatch`. Runs so far: 2982275 (α=1, 2/4 gates), 2982451 (α
sweep), 2982519 (α=1.02056 critical point).

**Verified finding (job 2982451):** a Chebyshev-collocation Orr–Sommerfeld
solve at R=5772.22 gives `c = 0.26156594-0.00007779i` at α=1 (identical to 8
digits at N=48/64/96), and `c = 0.26400174-0.00000000i` at α=1.02056 — the
established neutral critical point (`c_r = 0.26400074` in the literature),
to ~1e-6. The documented `c = 0.26471842+0i` in `PROCESS.md` is **not** the
α=1 eigenvalue under the standard half-width Reynolds-number convention
(delta 3.15e-3); the α sweep shows `c_r = 0.26471842` near α≈1.0265 with a
small negative `c_i`. We do not loosen the baseline tolerance or change the
documented reference to manufacture a pass: `DESKMCP_SCIENCE_ALPHA` and
`DESKMCP_SCIENCE_REFERENCE` let the operator choose an independently published
known-answer point instead, and `PROCESS.md`'s value is recorded as an open
question in `docs/CHANGELOG.md`.

## Provenance

Sources for the case and its contract:
`/scratch/rahimk/repos/example-using-agenticai/naca-papers/PROCESS.md`
(NTRS-19930092040, Lessen 1950) and
`/project/aip-rahimk/autonomous-researcher-v1/NOTES.md` (physics gates).

## Known answer

Poiseuille / Orr–Sommerfeld stability problem at alpha = 1, R = 5772.22:
`c = 0.26471842 + 0i`. The point is to reproduce a known answer with an
auditable method, not to generate plausible prose.

## Mandatory gates (all four before any prose review)

1. **Baseline-match gate** — reproduce the published eigenvalue
   `c = 0.26471842+0i` within the documented tolerance before any further
   claim. This is non-negotiable per `PROCESS.md`.
2. **Residual convergence** — record the residual history of the eigenvalue
   solve and show it converges, not merely terminates.
3. **Two-level mesh refinement** — run at two discretization levels and show
   the eigenvalue is stable under refinement.
4. **Conservation** — check the relevant conservation/balance quantity for the
   computed eigenfunction.

Only after those bars may an agent write a natural-language review. Every
failed run keeps its log, per `PROCESS.md`: per-run dirs keyed by job/task id,
a job-id -> outcome -> what-changed changelog, and three independent validation
bars.

## Environment gotchas

Science jobs use `module --force purge; module load StdEnv/2026; module load
scipy-stack/2026b` — `scipy-stack/2026b` requires `StdEnv/2026`, not
`StdEnv/2023` (documented in `PROCESS.md`). All I/O under `$SCRATCH`; only small
cleaned results are promoted to the project. `ScienceAgentBench` is a
gather-only schema reference, not a dependency.
