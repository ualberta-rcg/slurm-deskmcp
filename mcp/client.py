#!/usr/bin/env python3
"""Tiny MCP Streamable HTTP client with append-only provenance events.

Standard library only. Used by agent/loop.py INSIDE the Slurm job; it never
connects to a non-loopback address and never logs credentials.

    python3 -I mcp/client.py --url http://127.0.0.1:$MCP_PORT/mcp --self-test
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import events  # noqa: E402

PROTOCOL_VERSION = "2025-06-18"
SECRET_KEY_RE = re.compile(r"(?i)(authorization|api[_-]?key|token|passwd|password|secret|tyk_key)")
SECRET_VALUE_RE = re.compile(
    r"(?i)(bearer\s+[A-Za-z0-9._\-]{8,}|sk-[A-Za-z0-9._\-]{12,}|"
    r"TYK_KEY\s*=\s*\S+|\b[A-Fa-f0-9]{40,}\b)"
)


def scrub(value):
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if SECRET_KEY_RE.search(str(k)) else scrub(v))
                for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, str):
        return SECRET_VALUE_RE.sub("[REDACTED]", value)
    return value


def hash_observation(text: str) -> str:
    return hashlib.sha256(text.encode(errors="replace")).hexdigest()


def result_text(reply):
    """Unwrap tools/call: the payload is result.content[0].text, not the wrapper."""
    res = reply.get("result", reply.get("error", {}))
    if isinstance(res, dict) and isinstance(res.get("content"), list):
        parts = [c.get("text", "") for c in res["content"]
                 if isinstance(c, dict) and c.get("type") == "text"]
        if parts:
            return "".join(parts)
    return json.dumps(res, sort_keys=True, default=str)


class MCPClient:
    def __init__(self, url, run_root=None, token_file=None, timeout=30):
        if not re.match(r"^http://(127\.0\.0\.1|localhost):\d+/mcp/?$", url):
            raise ValueError("MCP client is loopback-only in v1")
        self.url = url
        self.timeout = timeout
        self.session_id = None
        self.token = Path(token_file).read_text().strip() if token_file else None
        self.run_root = Path(run_root or os.environ.get("RUN_ROOT", "."))
        self.run_root.mkdir(parents=True, exist_ok=True)
        self.events_path = self.run_root / "events.jsonl"
        self._rid = 0
        # Provider/role/model are set by the agent loop for semconv attribution.
        self.provider = self.role = self.model = ""

    def _post(self, method, params=None, expect_reply=True):
        self._rid += 1
        msg = {"jsonrpc": "2.0", "method": method}
        if expect_reply:
            msg["id"] = self._rid
        if params is not None:
            msg["params"] = params
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        req = urllib.request.Request(self.url, data=json.dumps(msg).encode(),
                                     headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            sid = resp.headers.get("Mcp-Session-Id")
            if sid:
                self.session_id = sid
            raw = resp.read(1 << 20)
        if not expect_reply or not raw:
            return {}
        return json.loads(raw)

    def initialize(self):
        reply = self._post("initialize", {"protocolVersion": PROTOCOL_VERSION,
            "capabilities": {}, "clientInfo": {"name": "deskmcp-agent", "version": "0.1.0"}})
        self._post("notifications/initialized", expect_reply=False)
        return reply

    def tools_list(self):
        return self._post("tools/list", {}).get("result", {}).get("tools", [])

    def tools_call(self, name, args=None, *, step=0, model="", endpoint=""):
        args = scrub(args or {})
        t0 = time.monotonic()
        try:
            reply = self._post("tools/call", {"name": name, "arguments": args})
            text = result_text(reply)
            err = ""
        except (OSError, urllib.error.HTTPError, ValueError) as exc:
            text = json.dumps({"error": type(exc).__name__})
            err = type(exc).__name__
        latency = int((time.monotonic() - t0) * 1000)
        event = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                 "job_id": os.environ.get("SLURM_JOB_ID", "unknown"),
                 "step": step, "tool": name, "args": args,
                 "model": model, "endpoint": endpoint,
                 "latency_ms": latency, "observation_sha256": hash_observation(text),
                 "redaction": "clean" if "[REDACTED]" not in text else "redacted"}
        if err:
            event["transport_error"] = err
        # semconv attributes (semantic-conventions-genai) on the same event.
        event = events.decorate(event, method="tools/call",
                                session_id=self.session_id or "",
                                provider=self.provider, role=self.role,
                                model=self.model or model)
        # Hashing the observation avoids embedding screen content in the trace.
        self._append(event)
        return scrub(text), event

    def _append(self, event):
        with open(self.events_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, sort_keys=True) + "\n")
        os.chmod(self.events_path, 0o600)

    def write_tools_snapshot(self, tools):
        path = self.run_root / "tools.json"
        path.write_text(json.dumps(tools, indent=2) + "\n")
        os.chmod(path, 0o600)
        return path


def self_test():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        c = MCPClient("http://127.0.0.1:49999/mcp", run_root=tmp)
        text, event = c.tools_call("browser.fixture_action",
                                   {"kind": "type", "value": "sk-abcdefghijklmnop1234",
                                    "Authorization": "Bearer deadbeefdeadbeef",
                                    "api_key": "TYK_KEY=should-not-appear"},
                                   step=1, model="test", endpoint="/v1/chat/completions")
        assert event["redaction"] == "clean", "key-shaped value leaked into observation"
        assert event["args"]["Authorization"] == "[REDACTED]", "secret key not scrubbed"
        assert event["args"]["api_key"] == "[REDACTED]", "secret key not scrubbed"
        assert event["observation_sha256"] and event["job_id"] and event["ts"]
        assert set(("ts", "job_id", "step", "model", "tool")).issubset(event)
        assert result_text({"result": {"content": [
            {"type": "text", "text": '{"ok": true}'}], "isError": False}}) == '{"ok": true}'
        assert result_text({"error": {"code": -32601}}) == '{"code": -32601}'
        written = (Path(tmp) / "events.jsonl").read_text()
        for secret in ("DESKMCP_FAKE_TOKEN", "deadbeefdeadbeef", "sk-abcdefghijklmnop1234",
                       "TYK_KEY=should-not-appear", "should-not-appear"):
            assert secret not in written, f"{secret} reached events.jsonl"
    print("SELF_TEST=PASS (redaction, attribution, hashed observation)")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:49999/mcp")
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--token-file", default=os.environ.get("DESKMCP_MCP_TOKEN_FILE", ""))
    ap.add_argument("--call", default="")
    ap.add_argument("--args", default="{}")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    c = MCPClient(args.url, run_root=args.run_root, token_file=args.token_file)
    print(json.dumps(c.initialize(), indent=2))
    tools = c.tools_list()
    c.write_tools_snapshot(tools)
    print(f"tools_count={len(tools)} snapshot={args.run_root}/tools.json")
    if args.call:
        text, event = c.tools_call(args.call, json.loads(args.args))
        print(f"CALL_RESULT tool={args.call} event={json.dumps(event, sort_keys=True)}")
        print(text[:4000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
