#!/usr/bin/env python3
"""Shared JSON-RPC core for stdio and node-local Unix-socket MCP transports.

No cluster-network listener: stdio is launched by `srun`/the agent loop, and the
Unix socket lives under $SLURM_TMPDIR (0600). Both use mcp/registry.py's
capability-gated tools/list + dispatch, so another AI sees the same contract as
the in-job loopback /mcp sidecar. Every call appends a semconv event.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import events  # noqa: E402
import registry  # noqa: E402
from client import hash_observation, scrub  # noqa: E402

PROTOCOL_VERSION = "2025-06-18"
SERVER_INFO = {"name": "deskmcp-mcp-peer", "version": "0.2.0"}


def token_path():
    p = os.environ.get("DESKMCP_PEER_TOKEN_FILE")
    if p:
        return Path(p)
    return Path(os.environ.get("RUN_ROOT", ".")) / "peer.token"


def ensure_token():
    p = token_path()
    if not p.is_file():
        import secrets
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(secrets.token_hex(8) + "\n")
        os.chmod(p, 0o600)
    return p.read_text().strip()


def authorized(msg, expected):
    import secrets
    return bool(expected and secrets.compare_digest(
        str(msg.get("deskmcp_token", "")), expected))


def record_event(method, name, result, source):
    """Append one scrubbed, semconv-decorated event (never embeds screen content)."""
    text = json.dumps(result, sort_keys=True, default=str)
    event = events.decorate({
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "job_id": os.environ.get("SLURM_JOB_ID", "unknown"),
        "step": 0, "tool": name if method == "tools/call" else "",
        "args": {}, "model": "", "endpoint": source,
        "latency_ms": 0, "observation_sha256": hash_observation(scrub(text)),
        "redaction": "clean" if "[REDACTED]" not in text else "redacted",
    }, method=method, session_id=source)
    p = Path(os.environ.get("RUN_ROOT", ".")) / "events.jsonl"
    with open(p, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, sort_keys=True) + "\n")
    os.chmod(p, 0o600)


def handle(msg, expected="", source="stdio"):
    """Return a JSON-RPC reply dict, or None for notifications."""
    if not isinstance(msg, dict):
        return {"jsonrpc": "2.0", "id": None,
                "error": {"code": -32600, "message": "invalid request"}}
    rid, method = msg.get("id"), msg.get("method", "")
    if expected and not authorized(msg, expected):
        return {"jsonrpc": "2.0", "id": rid,
                "error": {"code": -32001, "message": "unauthorized"}}
    if method.startswith("notifications/"):
        return None
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": rid,
                "result": {"protocolVersion": PROTOCOL_VERSION,
                           "capabilities": {"tools": {}}, "serverInfo": SERVER_INFO}}
    if method == "tools/list":
        result = {"tools": registry.tools_list()}
        record_event(method, "", result, source)
        return {"jsonrpc": "2.0", "id": rid, "result": result}
    if method == "tools/call":
        params = msg.get("params", {}) or {}
        name, args = params.get("name", ""), params.get("arguments", {}) or {}
        result = registry.dispatch(name, args)
        record_event(method, name, result, source)
        content = [{"type": "text", "text": json.dumps(result, default=str)}]
        return {"jsonrpc": "2.0", "id": rid,
                "result": {"content": content,
                           "isError": bool(result.get("ok") is False)}}
    return {"jsonrpc": "2.0", "id": rid,
            "error": {"code": -32601, "message": "method not found"}}
