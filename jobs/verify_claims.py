#!/usr/bin/env python3
"""Ownership gate: a green liveness check is not proof the resource is OURS.

v1's `xdpyinfo`, `/json/version` and `/health` gates would all pass if another
job on the same node owned the display or port. This checks the allocation
claims written by jobs/allocate.py, the X server's lock PID, and (optionally)
that the loopback services echo our claim token in /health.

    python3 -I -B jobs/verify_claims.py                    # claims + X lock
    python3 -I -B jobs/verify_claims.py --health          # + /health token echo

Prints OWNERSHIP_GATE=PASS|FAIL; never prints the token or any credential.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from allocate import pid_alive, read_claim  # noqa: E402


def health(port, token, timeout=3):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health",
                                   timeout=timeout) as r:
            return bool(r.status == 200 and
                        json.loads(r.read(4096)).get("claim") == token)
    except (OSError, ValueError):
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--allocation", default=os.environ.get("DESKMCP_ALLOCATION", ""))
    ap.add_argument("--health", action="store_true")
    args = ap.parse_args()
    path = Path(args.allocation) if args.allocation else \
        Path(os.environ.get("RUN_ROOT", ".")) / "allocation.json"
    problems = []
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        print(f"OWNERSHIP_GATE=FAIL reason=allocation_unreadable {type(exc).__name__}")
        return 1
    token = os.environ.get("DESKMCP_CLAIM_TOKEN", "")
    if not token or token != doc.get("claim_token"):
        problems.append("claim_token")
    if doc.get("job_id") != os.environ.get("SLURM_JOB_ID", ""):
        problems.append("job_id")
    if doc.get("array_task_id", "") != os.environ.get("SLURM_ARRAY_TASK_ID", ""):
        problems.append("array_task_id")
    if not pid_alive(doc.get("pid")):
        problems.append("owner_pid_dead")

    claim_paths = [doc.get("claims", {}).get("display", "")] + \
        list(doc.get("claims", {}).get("ports", {}).values())
    checked = 0
    for name in filter(None, claim_paths):
        info = read_claim(Path(name))
        if (not info or info.get("claim_token") != token or
                info.get("job_id") != os.environ.get("SLURM_JOB_ID", "") or
                not pid_alive(info.get("pid"))):
            problems.append("claim:" + Path(name).name)
        checked += 1
    if checked < len(doc.get("ports", {})) + len(doc.get("eval_ports", [])) + 1:
        problems.append("claim_count")

    disp = doc.get("display")
    lock = Path(f"/tmp/.X{disp}-lock")
    try:
        lock_pid = int(lock.read_text().split()[0])
        want = int(os.environ.get("DESKMCP_DISPLAY_PID", "0") or 0)
        if not pid_alive(lock_pid) or (want and lock_pid != want):
            problems.append("x_lock_pid")
    except (OSError, ValueError, IndexError):
        problems.append("x_lock_missing")

    if args.health:
        for name in ("DESKMCP_FIXTURE_PORT", "MCP_PORT"):
            port = os.environ.get(name, "")
            if port and not health(port, token):
                problems.append("health:" + name)

    ok = not problems
    print(f"OWNERSHIP_GATE={'PASS' if ok else 'FAIL'} claims={checked} "
          f"display=:{disp} x_lock={'yes' if lock.exists() else 'no'} "
          f"health={'checked' if args.health else 'skipped'} "
          f"problems={','.join(problems) or 'none'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
