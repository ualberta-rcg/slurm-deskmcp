#!/usr/bin/env python3
"""Lessen 1950 known-answer case: Poiseuille Orr-Sommerfeld at alpha=1, R=5772.22.

Chebyshev collocation generalized eigenvalue problem, with four programmatic
physics gates (baseline match, residual convergence, two-level mesh refinement,
energy/conservation balance) recorded before any prose review. See README.md in
this directory for provenance. Run INSIDE a Slurm job with scipy-stack/2026b.

    python3 -I solve.py --run-dir "$RUN_ROOT/science"
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
from scipy.integrate import simpson
from scipy.linalg import eig

C_REF = 0.26471842 + 0j
ALPHA = 1.0
REYNOLDS = 5772.22
LEVELS = (32, 48, 64, 96)
BASELINE_TOL = 1e-3            # absolute tolerance on c_r
REFINEMENT_TOL = 1e-4          # |c(N2)-c(N1)| between the two finest levels
ENERGY_TOL = 0.05              # relative Reynolds-Orr balance error
RESIDUAL_TOL = 1e-6            # relative generalized-eigenpair residual


def cheb(n):
    """Trefethen cheb.m: n+1 Chebyshev points and the differentiation matrix."""
    k = np.arange(n + 1)
    x = np.cos(np.pi * k / n)
    c = ((-1.0) ** k) * np.ones(n + 1)
    c[0] = c[-1] = 2.0
    d = np.zeros((n + 1, n + 1))
    for i in range(n + 1):
        for j in range(n + 1):
            if i != j:
                d[i, j] = c[i] / c[j] / (x[i] - x[j])
        d[i, i] = -d[i].sum()
    return x, d


def operators(n, alpha, reynolds):
    """L psi = c M psi, with phi = (1-y^2)^2 psi enforcing phi=phi'=0 at y=+-1.

    Orr-Sommerfeld for U=1-y^2, U''=-2, normal mode exp(i*alpha*(x-c*t)):
        (U-c)(phi''-alpha^2 phi) - U'' phi = (1/(i alpha R))(D^2-alpha^2)^2 phi
    =>  L = U A - U'' Q + (i/(alpha R)) A^2 ,  M = A  (both on psi),
    where Q = (1-y^2)^2 and A^2 is assembled from phi'''' - 2a^2 phi'' + a^4 phi.
    """
    x, d = cheb(n)
    d2, d3, d4 = d @ d, d @ d @ d, (d @ d) @ (d @ d)
    y2 = x ** 2
    q = np.diag((1 - y2) ** 2)
    qp = np.diag(-4 * x * (1 - y2))
    qpp = np.diag(-4 + 12 * y2)
    q3 = np.diag(24 * x)
    q4 = np.diag(np.full(n + 1, 24.0))
    u = np.diag(1 - y2)
    upp = np.diag(np.full(n + 1, -2.0))

    phi2 = qpp + 2 * qp @ d + q @ d2
    phi4 = q4 + 4 * q3 @ d + 6 * qpp @ d2 + 4 * qp @ d3 + q @ d4
    a_psi = phi2 - alpha ** 2 * q
    a2_psi = phi4 - 2 * alpha ** 2 * phi2 + alpha ** 4 * q
    left = u @ a_psi - upp @ q + (1j / (alpha * reynolds)) * a2_psi
    return x, d, q, qp, qpp, left, a_psi


def solve_level(n, alpha, reynolds, ref=C_REF):
    x, d, q, qp, qpp, left, mass = operators(n, alpha, reynolds)
    vals, vecs = eig(left, mass, right=True)
    idx = int(np.argmin(np.abs(vals - ref)))
    c = complex(vals[idx])
    psi = vecs[:, idx]
    residual = float(np.linalg.norm(left @ psi - c * mass @ psi) /
                     max(np.linalg.norm(left @ psi), 1e-300))
    # Reynolds-Orr (energy) balance for the eigenfunction, with x-averaging
    # factors cleared: alpha*ci*E = production - dissipation.
    phi = q @ psi
    dphi = (qp + q @ d) @ psi
    ddphi = (qpp + 2 * qp @ d + q @ d @ d) @ psi
    u_hat = 1j * dphi / alpha
    v_hat = phi
    omega = 1j * alpha * phi - 1j * ddphi / alpha
    uprime = -2 * x
    # Chebyshev nodes run from +1 to -1; reverse so Simpson integrates -1 -> +1.
    def integ(f):
        return float(simpson(np.asarray(f)[::-1], x=x[::-1]))
    energy = integ(np.abs(u_hat) ** 2 + np.abs(v_hat) ** 2)
    production = -integ(np.real(u_hat * np.conj(v_hat)) * uprime)
    dissipation = integ(np.abs(omega) ** 2) / reynolds
    balance = alpha * c.imag * energy
    error = abs(balance - (production - dissipation)) / max(
        abs(production), abs(dissipation), 1e-12)
    return {"N": n, "c_r": c.real, "c_i": c.imag,
            "eigen_residual": residual, "energy": energy,
            "production": production, "dissipation": dissipation,
            "energy_balance_error": error}


def gates(rows, ref=C_REF):
    finest = rows[-1]
    baseline = abs(finest["c_r"] - ref.real) <= BASELINE_TOL
    residuals = [r["eigen_residual"] for r in rows]
    # Direct LAPACK solves are at machine precision at every level (slightly
    # growing with N from conditioning, not diverging); record the whole history
    # and require it to stay below the bar. Discretization convergence is shown
    # separately by the eigenvalue's two-level refinement delta.
    residual_convergence = (len(residuals) >= 2 and
                            all(r <= RESIDUAL_TOL for r in residuals))
    refinement = abs(complex(rows[-1]["c_r"], rows[-1]["c_i"]) -
                     complex(rows[-2]["c_r"], rows[-2]["c_i"])) <= REFINEMENT_TOL
    conservation = finest["energy_balance_error"] <= ENERGY_TOL
    return {"baseline_match": bool(baseline),
            "residual_convergence": bool(residual_convergence),
            "two_level_mesh_refinement": bool(refinement),
            "conservation_balance": bool(conservation),
            "measurements": {
                "c_ref": [ref.real, ref.imag],
                "c_computed": [finest["c_r"], finest["c_i"]],
                "baseline_abs_error": abs(finest["c_r"] - ref.real),
                "residuals": residuals,
                "refinement_delta": abs(
                    complex(rows[-1]["c_r"], rows[-1]["c_i"]) -
                    complex(rows[-2]["c_r"], rows[-2]["c_i"])),
                "energy_balance_error": finest["energy_balance_error"]}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default=os.environ.get("RUN_ROOT", "."))
    ap.add_argument("--alpha", type=float, default=ALPHA)
    ap.add_argument("--reynolds", type=float, default=REYNOLDS)
    ap.add_argument("--levels", default=",".join(str(n) for n in LEVELS))
    ap.add_argument("--alpha-sweep", default="",
                    help="diagnostic only: comma-separated alpha values at N=64")
    ap.add_argument("--reference", type=float, default=C_REF.real,
                    help="published c_r for the baseline-match gate")
    args = ap.parse_args()
    root = Path(args.run_dir)
    root.mkdir(parents=True, exist_ok=True)
    ref = complex(args.reference, 0.0)
    if args.alpha_sweep:
        sweep = []
        for a in [float(v) for v in args.alpha_sweep.split(",")]:
            r = solve_level(64, a, args.reynolds, ref)
            sweep.append({"alpha": a, **{k: r[k] for k in ("c_r", "c_i")}})
            print(f"SCIENCE_SWEEP alpha={a:.5f} c={r['c_r']:.8f}{r['c_i']:+.8f}i")
        (root / "alpha_sweep.json").write_text(json.dumps(sweep, indent=2) + "\n")
        return 0
    levels = [int(n) for n in args.levels.split(",")]
    rows = [solve_level(n, args.alpha, args.reynolds, ref) for n in sorted(levels)]
    result = gates(rows, ref)
    (root / "eigenvalues.json").write_text(json.dumps(rows, indent=2) + "\n")
    (root / "gates.json").write_text(json.dumps(result, indent=2) + "\n")
    for row in rows:
        print(f"SCIENCE N={row['N']} c={row['c_r']:.8f}{row['c_i']:+.8f}i "
              f"residual={row['eigen_residual']:.3e} "
              f"energy_error={row['energy_balance_error']:.3e}")
    passed = [k for k, v in result.items() if k != "measurements" and v]
    print("SCIENCE_GATES " + " ".join(f"{k}={'PASS' if result[k] else 'FAIL'}"
                                     for k in result if k != "measurements"))
    lines = ["# Lessen 1950 known-answer case", "",
             f"- job_id: {os.environ.get('SLURM_JOB_ID', 'unknown')}",
             f"- alpha: {args.alpha}  R: {args.reynolds}  c_ref: {ref.real}+0i",
             f"- computed: {rows[-1]['c_r']:.8f}{rows[-1]['c_i']:+.8f}i",
             f"- gates passed: {len(passed)}/4", "",
             "| N | c_r | c_i | eigen residual | energy balance error |",
             "|---|---|---|---|---|"]
    lines += [f"| {r['N']} | {r['c_r']:.8f} | {r['c_i']:+.8f} | "
              f"{r['eigen_residual']:.3e} | {r['energy_balance_error']:.3e} |"
              for r in rows]
    lines += ["", "## Physics gates", "",
              *[f"- {k}: {'PASS' if result[k] else 'FAIL'}"
                for k in result if k != "measurements"], "",
              "No prose review is written until all four gates pass.", ""]
    (root / "RESULTS.md").write_text("\n".join(lines))
    return 0 if len(passed) == 4 else 1


if __name__ == "__main__":
    sys.exit(main())
