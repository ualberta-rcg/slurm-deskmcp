#!/usr/bin/env python3
"""Tiny stdio MCP client for the zero-change mcp-vnc prototype.

Inside a Slurm job only. The child inherits VNC_* from the job environment, so
the one-time VNC password never appears on a command line or in a log. Events
follow the same append-only schema as mcp/client.py.

    python3 -I mcp/stdio_client.py --argv '["node","dist/index.js"]' \
      --cwd "$TMP/mcp-vnc" --run-root "$RUN_ROOT"
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from client import PROTOCOL_VERSION, hash_observation, scrub  # noqa: E402


class StdioMCP:
    def __init__(self, argv, cwd, run_root, server_log, timeout=90):
        self.timeout = timeout
        self.run_root = Path(run_root)
        self.run_root.mkdir(parents=True, exist_ok=True)
        self.events_path = self.run_root / "events.jsonl"
        self._rid = 0
        self._lines = queue.Queue()
        log = open(server_log, "w", encoding="utf-8")
        self.proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=log,
                                     text=True, bufsize=1, env=os.environ.copy())
        self.log = log
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        for line in self.proc.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def _send(self, method, params=None, expect_reply=True):
        self._rid += 1
        rid = self._rid
        msg = {"jsonrpc": "2.0", "method": method}
        if expect_reply:
            msg["id"] = rid
        if params is not None:
            msg["params"] = params
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        if not expect_reply:
            return {}
        deadline = time.monotonic() + self.timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError(f"no reply to {method}")
            try:
                line = self._lines.get(timeout=left)
            except queue.Empty as exc:
                raise TimeoutError(f"no reply to {method}") from exc
            if line is None:
                raise RuntimeError("stdio server exited")
            if not line.strip():
                continue
            obj = json.loads(line)
            if obj.get("id") == rid:
                return obj

    def initialize(self):
        reply = self._send("initialize", {
            "protocolVersion": PROTOCOL_VERSION, "capabilities": {},
            "clientInfo": {"name": "adesk-vnc-proto", "version": "0.1.0"}})
        self._send("notifications/initialized", expect_reply=False)
        return reply

    def tools_list(self):
        return self._send("tools/list", {}).get("result", {}).get("tools", [])

    def call(self, name, args, step, screenshot=""):
        args = scrub(args or {})
        t0 = time.monotonic()
        try:
            reply = self._send("tools/call", {"name": name, "arguments": args})
            result = reply.get("result", reply.get("error", {}))
            content = result.get("content", []) if isinstance(result, dict) else []
            text = "".join(c.get("text", "") for c in content
                           if isinstance(c, dict) and c.get("type") == "text")
            if not text:
                text = json.dumps(result, sort_keys=True, default=str)
            if screenshot:
                for c in content:
                    if isinstance(c, dict) and c.get("type") == "image" and c.get("data"):
                        Path(screenshot).write_bytes(base64.b64decode(c["data"]))
                        os.chmod(screenshot, 0o600)
                        break
            err = ""
        except (OSError, ValueError, TimeoutError, RuntimeError) as exc:
            text, err = json.dumps({"error": type(exc).__name__}), type(exc).__name__
        event = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                 "job_id": os.environ.get("SLURM_JOB_ID", "unknown"),
                 "step": step, "tool": name, "args": args,
                 "model": "", "endpoint": "stdio:mcp-vnc",
                 "latency_ms": int((time.monotonic() - t0) * 1000),
                 "observation_sha256": hash_observation(text),
                 "redaction": "clean" if "[REDACTED]" not in text else "redacted"}
        if err:
            event["transport_error"] = err
        with open(self.events_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, sort_keys=True) + "\n")
        os.chmod(self.events_path, 0o600)
        return scrub(text), event

    def close(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
        self.log.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--argv", required=True, help="JSON list: child argv")
    ap.add_argument("--cwd", required=True)
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    ap.add_argument("--server-log", default="")
    args = ap.parse_args()
    root = Path(args.run_root)
    c = StdioMCP(json.loads(args.argv), args.cwd, root,
                 args.server_log or str(root / "vnc_server.log"))
    try:
        reply = c.initialize()
        tools = c.tools_list()
        tools_path = root / "tools_vnc.json"
        tools_path.write_text(json.dumps(tools, indent=2) + "\n")
        os.chmod(tools_path, 0o600)
        names = [t.get("name", "") for t in tools]
        print(f"VNC_PROTO tools={len(names)} names={','.join(names)} "
              f"protocol={reply.get('result', {}).get('protocolVersion')}")
        ok = 0
        calls = [("vnc_screenshot", {"delay": 200}),
                 ("vnc_move_mouse", {"x": 200, "y": 150}),
                 ("vnc_key_press", {"key": "Escape"})]
        for step, (name, cargs) in enumerate(calls, start=1):
            if name not in names:
                print(f"VNC_PROTO step={step} tool={name} status=missing")
                continue
            text, event = c.call(name, cargs, step,
                                 screenshot=str(root / "vnc_screenshot.png")
                                 if name == "vnc_screenshot" else "")
            result = json.loads(text) if text.strip().startswith("{") else {}
            good = "error" not in result and not event.get("transport_error")
            ok += bool(good)
            print(f"VNC_PROTO step={step} tool={name} "
                  f"status={'ok' if good else 'failed'} latency_ms={event['latency_ms']}")
        print(f"VNC_PROTO_RESULT ok={ok}/{len(calls)} events={c.events_path}")
        return 0 if ok == len(calls) else 1
    finally:
        c.close()


if __name__ == "__main__":
    sys.exit(main())
