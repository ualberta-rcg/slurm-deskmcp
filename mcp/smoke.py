#!/usr/bin/env python3
"""Zero-model MCP smoke: tools/list + a few tools/call with provenance.

Proves the tool contract works inside the job WITHOUT needing an Aleph key or
any model calls. Run inside the job after mcp/server.py is listening.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from client import MCPClient  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=f"http://127.0.0.1:{os.environ.get('MCP_PORT', '49999')}/mcp")
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    ap.add_argument("--fixture-url", default="")
    args = ap.parse_args()

    c = MCPClient(args.url, run_root=args.run_root,
                  token_file=os.environ.get("DESKMCP_MCP_TOKEN_FILE", ""))
    reply = c.initialize()
    tools = c.tools_list()
    c.write_tools_snapshot(tools)
    names = [t["name"] for t in tools]
    print(f"SMOKE tools={len(names)} protocol={reply.get('result', {}).get('protocolVersion')}")

    calls = [
        ("browser.list_targets", {}),
        ("browser.fixture_get", {}),
        ("browser.fixture_action", {"kind": "type", "target": "name", "value": "adesk"}),
        ("browser.fixture_action", {"kind": "submit", "target": "go", "value": "adesk"}),
        ("browser.fixture_get", {}),
        ("desktop.screenshot", {}),
        ("desktop.windows", {}),
        ("slurm.job_status", {"job_id": os.environ.get("SLURM_JOB_ID", "")}),
        ("router.list_capabilities", {}),
        ("run_shell", {"cmd": "echo should-be-denied"}),
    ]
    ok = 0
    for step, (name, targs) in enumerate(calls, start=1):
        text, event = c.tools_call(name, targs, step=step, model="", endpoint="")
        result = json.loads(text)
        denied = result.get("error") == "TOOL_DENIED"
        unavailable = result.get("error") == "TOOL_UNAVAILABLE"
        tool_ok = denied if name == "run_shell" else (
            unavailable or result.get("ok") is not False)
        ok += bool(tool_ok)
        status = "denied" if denied else "unavailable" if unavailable else (
            "ok" if tool_ok else "failed")
        print(f"SMOKE step={step} tool={name} status={status} "
              f"latency_ms={event['latency_ms']} redaction={event['redaction']}")
    print(f"SMOKE_RESULT ok={ok}/{len(calls)} events={c.events_path}")
    return 0 if ok == len(calls) else 1


if __name__ == "__main__":
    sys.exit(main())
