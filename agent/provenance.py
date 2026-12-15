#!/usr/bin/env python3
"""Finalize the per-run provenance bundle: environment, Slurm, manifest, audit.

Standard library only; run INSIDE the job from the EXIT trap. Never dumps the
whole environment (credentials live there) and never prints a matching line of
the sentinel leak test.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SENTINEL = "ADESK_FAKE_TOKEN_7f3c91e0b4a"
KEY_SHAPED = re.compile(r"(?i)(TYK_KEY\s*=\s*\S+|bearer\s+[A-Za-z0-9._\-]{20,}|sk-[A-Za-z0-9._\-]{20,})")
# Non-secret field NAMES only: allocation/claim identifiers are deliberately
# absent (DESKMCP_CLAIM_TOKEN is never written into a provenance artifact).
SAFE_ENV = ("SLURM_JOB_ID", "SLURM_ARRAY_TASK_ID", "SLURM_NODELIST", "SLURM_TMPDIR",
            "SLURM_JOB_NAME", "DISPLAY", "DISP", "CDP_PORT", "MCP_PORT",
            "DESKMCP_FIXTURE_PORT", "DESKMCP_EVAL_PORTS", "VNC_PORT", "WEB_PORT",
            "DESKMCP_SIDECAR_PORT", "DESKMCP_ALLOCATION", "DESKMCP_CLAIM_DIR",
            "DESKMCP_ALLOC_ID",
            "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR",
            "HF_HOME", "TMP", "RUN_ROOT", "SCRATCH", "no_proxy")


def capture(argv, timeout=15):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
        return p.stdout[:20000]
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"capture failed: {type(exc).__name__}\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    ap.add_argument("--task", default=os.environ.get("DESKMCP_TASK", ""))
    args = ap.parse_args()
    root = Path(args.run_root)
    root.mkdir(parents=True, exist_ok=True)

    env_lines = ["# Non-secret environment subset only (no env dump)."]
    env_lines += [f"{k}={os.environ.get(k, '')}" for k in SAFE_ENV]
    (root / "environment.txt").write_text("\n".join(env_lines) + "\n")

    jid = os.environ.get("SLURM_JOB_ID", "")
    slurm = ["# Slurm facts (read-only).", capture(["scontrol", "--version"])]
    if jid:
        slurm.append(capture(["sacct", "-j", jid, "--format=JobID,State,Elapsed,AllocCPUS,ReqMem,MaxRSS"]))
        slurm.append(capture(["seff", jid]))
    (root / "slurm.txt").write_text("\n".join(slurm))

    summary = root / "SUMMARY.md"
    if not summary.exists():
        events = root / "events.jsonl"
        steps = events.read_text(errors="ignore").count("\n") if events.is_file() else 0
        summary.write_text(
            f"# Agent desktop run\n\n- job_id: {jid or 'unknown'}\n"
            f"- task: {args.task}\n- tool_calls: {steps}\n"
            f"- agent_loop: not run (smoke only)\n"
            f"- external_provider_calls: 0 (gated off)\n")

    leaks = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.name == "manifest.json":
            continue
        if p.suffix in (".mp4", ".png", ".pdf", ".sif", ".tar", ".gz"):
            continue  # binary: covered by hashes, not by the text scan
        text = p.read_text(errors="ignore")
        if SENTINEL in text or KEY_SHAPED.search(text):
            leaks.append(str(p.relative_to(root)))
    (root / "redaction_audit.json").write_text(json.dumps(
        {"sentinel_in_text_artifacts": bool(leaks), "files_of_concern": leaks,
         "binary_frames_hashed_not_scanned": True}, indent=2) + "\n")

    manifest = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.name != "manifest.json":
            manifest[str(p.relative_to(root))] = {
                "bytes": p.stat().st_size,
                "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(f"PROVENANCE=done files={len(manifest)} redaction={'LEAK' if leaks else 'CLEAN'}")
    return 1 if leaks else 0


if __name__ == "__main__":
    sys.exit(main())
