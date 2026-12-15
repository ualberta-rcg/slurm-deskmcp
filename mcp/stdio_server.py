#!/usr/bin/env python3
"""Stdio MCP transport (JSON-RPC 2.0, one JSON object per line).

    python3 -I -B mcp/stdio_server.py < requests.jsonl

Designed for an `srun`-launched sidecar: stdout carries ONLY JSON-RPC replies,
stderr carries diagnostics. No network listener, no credentials on argv.
`DESKMCP_PEER_TOKEN` in the environment may require an `deskmcp_token` field.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import transport  # noqa: E402


def main():
    expected = os.environ.get("DESKMCP_PEER_TOKEN", "")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            print(json.dumps({"jsonrpc": "2.0", "id": None,
                              "error": {"code": -32700, "message": "parse error"}}),
                  flush=True)
            continue
        reply = transport.handle(msg, expected=expected, source="stdio")
        if reply is not None:
            print(json.dumps(reply, default=str), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
