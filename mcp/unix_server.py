#!/usr/bin/env python3
"""Node-local Unix-socket MCP transport (line-framed JSON-RPC 2.0).

Socket and peer token are 0600 under $SLURM_TMPDIR / $RUN_ROOT. `connection.yml`
contains PATHS and protocol facts only, never a token value. No cluster-network
listener, no credentials on argv, no env/header dumps.

    python3 -I -B mcp/unix_server.py --run-root "$RUN_ROOT"
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import transport  # noqa: E402


def socket_path():
    p = os.environ.get("DESKMCP_UNIX_SOCKET")
    if p:
        return Path(p)
    base = os.environ.get("SLURM_TMPDIR", "/tmp")
    aid = os.environ.get("DESKMCP_ALLOC_ID", os.environ.get("SLURM_JOB_ID", "local"))
    return Path(base) / f"deskmcp_{aid}.sock"


def write_connection(run_root, sock):
    """Advisory context for other AIs: paths only, no secrets."""
    p = Path(run_root) / "connection.yml"
    p.write_text(
        "# Advisory inter-agent context (no credentials, no network listener).\n"
        f"protocol: '{transport.PROTOCOL_VERSION}'\n"
        "transport: unix+stdio\n"
        f"socket: '{sock}'\n"
        f"peer_token_file: '{transport.token_path()}'\n"
        f"tools_json: '{Path(run_root) / 'tools.json'}'\n"
        f"capabilities_json: '{Path(run_root) / 'capabilities.json'}'\n"
        f"run_root: '{run_root}'\n"
        "listener_scope: node_local_only\n")
    os.chmod(p, 0o600)


def serve_client(conn, expected):
    with conn:
        f = conn.makefile("rwb")
        for raw in f:
            try:
                msg = json.loads(raw.decode(errors="replace"))
            except ValueError:
                f.write(b'{"jsonrpc":"2.0","id":null,"error":{"code":-32700,'
                        b'"message":"parse error"}}\n')
                f.flush()
                continue
            reply = transport.handle(msg, expected=expected, source="unix")
            if reply is not None:
                f.write((json.dumps(reply, default=str) + "\n").encode())
                f.flush()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    args = ap.parse_args()
    root = Path(args.run_root)
    root.mkdir(parents=True, exist_ok=True)
    sock = socket_path()
    sock.unlink(missing_ok=True)
    expected = transport.ensure_token()
    write_connection(root, sock)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(sock))
    os.chmod(sock, 0o600)
    srv.listen(4)
    print(f"unix_listening={sock} mode=0600 token_file={transport.token_path()}",
          flush=True)
    try:
        while True:
            conn, _ = srv.accept()
            threading.Thread(target=serve_client, args=(conn, expected),
                             daemon=True).start()
    except KeyboardInterrupt:
        pass
    finally:
        srv.close()
        sock.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
