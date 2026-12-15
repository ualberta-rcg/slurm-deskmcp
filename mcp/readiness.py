#!/usr/bin/env python3
"""Ownership-checked readiness helpers (stdlib, in-job only).

A 200 from /health or a live X display proves something is up, not that it is
OURS. Callers must pass the same ownership check before trusting any readiness
signal on a shared node; see jobs/verify_claims.py for the CLI gate.

    from readiness import ownership, health_claim

No credentials are read; the claim token is compared, never printed.
"""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path


def allocation_doc(path=None):
    p = Path(path or os.environ.get("DESKMCP_ALLOCATION", "") or
             Path(os.environ.get("RUN_ROOT", ".")) / "allocation.json")
    return json.loads(p.read_text())


def ownership(doc=None, token=None):
    """Return a list of problems; empty means this job owns its allocation."""
    doc = doc or allocation_doc()
    token = token if token is not None else os.environ.get("DESKMCP_CLAIM_TOKEN", "")
    problems = []
    if not token or token != doc.get("claim_token"):
        problems.append("claim_token")
    if doc.get("job_id") != os.environ.get("SLURM_JOB_ID", ""):
        problems.append("job_id")
    if doc.get("array_task_id", "") != os.environ.get("SLURM_ARRAY_TASK_ID", ""):
        problems.append("array_task_id")
    return problems


def health_claim(port, token=None, timeout=3):
    """Return True only if the service on `port` echoes OUR claim token."""
    token = token if token is not None else os.environ.get("DESKMCP_CLAIM_TOKEN", "")
    if not token:
        return False
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health",
                                   timeout=timeout) as r:
            return bool(r.status == 200 and
                        json.loads(r.read(4096)).get("claim") == token)
    except (OSError, ValueError):
        return False


def ready(port, path="/health", timeout=3):
    """Plain liveness; only meaningful after ownership() and health_claim()."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}",
                                   timeout=timeout) as r:
            return r.status == 200
    except OSError:
        return False
