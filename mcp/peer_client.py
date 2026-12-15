#!/usr/bin/env python3
"""Attach another AI to the desktop through stdio or the node-local Unix socket.

    python3 -I -B mcp/peer_client.py --run-root "$RUN_ROOT"

Prints PEER_RESULT for both transports: initialize, capability-gated tools/list,
one real tools/call round trip, and capabilities.json/connection.yml checks.
No cluster-network listener, no token value printed or logged.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from client import result_text  # noqa: E402


class StdioPeer:
    name = "stdio"

    def __init__(self):
        # A peer sidecar needs the job's config but never credential-shaped env.
        env = {k: v for k, v in os.environ.items()
               if not re.search(r"(?i)(key|token|secret|passwd|password|credential)", k)}
        self.p = subprocess.Popen(
            [sys.executable, "-I", "-B", str(HERE / "stdio_server.py")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, bufsize=1, env=env)
        self.rid = 0

    def call(self, method, params=None):
        self.rid += 1
        msg = {"jsonrpc": "2.0", "id": self.rid, "method": method}
        if params is not None:
            msg["params"] = params
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        return json.loads(line) if line else {}

    def close(self):
        try:
            self.p.stdin.close()
            self.p.terminate()
            self.p.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            self.p.kill()


class UnixPeer:
    name = "unix"

    def __init__(self, sock, token):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.settimeout(10)
        self.s.connect(str(sock))
        self.f = self.s.makefile("rwb")
        self.token = token
        self.rid = 0

    def call(self, method, params=None):
        self.rid += 1
        msg = {"jsonrpc": "2.0", "id": self.rid, "method": method,
               "deskmcp_token": self.token}
        if params is not None:
            msg["params"] = params
        self.f.write((json.dumps(msg) + "\n").encode())
        self.f.flush()
        line = self.f.readline()
        return json.loads(line) if line else {}

    def close(self):
        try:
            self.f.close()
            self.s.close()
        except OSError:
            pass


def connection(root):
    p = Path(root) / "connection.yml"
    if not p.is_file():
        return {}
    return {m.group(1): m.group(2) for m in
            (re.match(r"^([a-z_]+): '([^']*)'", line) for line in
             p.read_text().splitlines()) if m}


def drive(peer, root):
    init = peer.call("initialize", {"protocolVersion": "2025-06-18",
                                    "capabilities": {},
                                    "clientInfo": {"name": "peer-ai", "version": "0.2"}})
    tools = peer.call("tools/list", {}).get("result", {}).get("tools", [])
    names = {t.get("name") for t in tools}
    call_name = "desktop.geometry" if "desktop.geometry" in names else "slurm.job_status"
    reply = peer.call("tools/call", {"name": call_name, "arguments": {}})
    text = result_text(reply)
    payload = {}
    try:
        payload = json.loads(text)
    except ValueError:
        pass
    caps = Path(root) / "capabilities.json"
    checks = {"initialize": init.get("result", {}).get("protocolVersion") == "2025-06-18",
              "tools_list": bool(tools), "tools_call": bool(text),
              "capability_gated": "app.launch" not in names or
                  "apps" in (caps.read_text() if caps.is_file() else ""),
              "capabilities_file": caps.is_file(),
              "no_token_in_reply": "deskmcp_token" not in text}
    ok = all(checks.values())
    print(f"PEER_RESULT transport={peer.name} ok={'yes' if ok else 'no'} "
          f"initialize={'ok' if checks['initialize'] else 'BAD'} tools={len(tools)} "
          f"call={call_name} call_ok={str(checks['tools_call']).lower()} "
          f"caps={'yes' if checks['capabilities_file'] else 'no'} "
          f"checks={','.join(k for k, v in checks.items() if not v) or 'none'} "
          f"payload_keys={','.join(sorted(payload)[:6])}")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    args = ap.parse_args()
    root = Path(args.run_root)
    conn = connection(root)
    peers = [StdioPeer()]
    sock = conn.get("socket") or os.environ.get("DESKMCP_UNIX_SOCKET", "")
    token_file = conn.get("peer_token_file")
    if sock and Path(sock).exists() and token_file and Path(token_file).is_file():
        try:
            peers.append(UnixPeer(sock, Path(token_file).read_text().strip()))
        except OSError:
            print("PEER_RESULT transport=unix ok=no reason=socket_connect_failed")
    else:
        print("PEER_RESULT transport=unix ok=no reason=no_connection_yml")
    results = []
    for p in peers:
        try:
            results.append(drive(p, root))
        finally:
            p.close()
    ok = sum(results)
    print(f"PEER_TRANSPORTS ok={ok}/{len(peers)} run_root={root}")
    return 0 if ok >= 2 and all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
