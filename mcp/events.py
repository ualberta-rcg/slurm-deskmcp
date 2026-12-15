#!/usr/bin/env python3
"""Semantic-convention trace attributes and per-model cost accounting.

Attribute names follow `semantic-conventions-genai` (gen_ai.execute_tool /
mcp.client spans), adapted to the append-only events.jsonl already produced by
mcp/client.py. `cost.json` records provider/model/role/tokens/latency so a
multi-model run can prove that work was actually split, not just routed.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path


def decorate(event, *, method="tools/call", session_id="", provider="", role="",
             model="", tokens_in=0, tokens_out=0, cost_units=0.0):
    """Add semconv names to a provenance event without dropping v1 fields."""
    out = dict(event)
    out.update({
        "mcp.method.name": method,
        "mcp.session.id": session_id or event.get("mcp.session.id", ""),
        "gen_ai.execute_tool.name": str(event.get("tool", "")),
        "gen_ai.tool.call.id": hashlib.sha256(
            f"{event.get('job_id', '')}:{event.get('step', '')}:"
            f"{event.get('tool', '')}:{event.get('ts', '')}".encode()).hexdigest()[:16],
        "gen_ai.client.token.usage": int(tokens_in) + int(tokens_out),
        "gen_ai.provider.name": provider,
        "gen_ai.request.model": model,
        "gen_ai.agent.role": role,
        "gen_ai.usage.input_tokens": int(tokens_in),
        "gen_ai.usage.output_tokens": int(tokens_out),
        "deskmcp.cost_units": float(cost_units),
    })
    return out


def append_cost(run_root, entry):
    """Append one measured model call to cost.json (0600, no credentials)."""
    p = Path(run_root or os.environ.get("RUN_ROOT", ".")) / "cost.json"
    try:
        rows = json.loads(p.read_text()) if p.is_file() else []
    except (OSError, ValueError):
        rows = []
    rows.append({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                 "job_id": os.environ.get("SLURM_JOB_ID", "unknown"),
                 **{k: entry.get(k) for k in (
                     "provider", "model", "role", "endpoint", "tokens_in",
                     "tokens_out", "cost_units", "latency_ms", "external")}})
    p.write_text(json.dumps(rows, indent=2, sort_keys=True) + "\n")
    os.chmod(p, 0o600)
    return p


def summary(run_root=None):
    p = Path(run_root or os.environ.get("RUN_ROOT", ".")) / "cost.json"
    try:
        rows = json.loads(p.read_text())
    except (OSError, ValueError):
        return {"calls": 0, "providers": [], "roles": [], "routes": [],
                "total_cost_units": 0.0, "external_calls": 0}
    return {"calls": len(rows),
            "providers": sorted({r.get("provider", "") for r in rows if r.get("provider")}),
            "roles": sorted({r.get("role", "") for r in rows if r.get("role")}),
            "routes": sorted({f"{r.get('provider','')}/{r.get('model','')}" for r in rows}),
            "total_cost_units": round(sum(float(r.get("cost_units", 0)) for r in rows), 6),
            "external_calls": sum(bool(r.get("external")) for r in rows)}
