#!/usr/bin/env python3
"""Minimal RFC6455 WebSocket client for the loopback Chrome DevTools endpoint.

Standard library only: the compute image has neither `websocket-client` nor
`mcp`/`playwright` wheels. Used INSIDE a Slurm job to read the live headful
browser's DOM and capture a page screenshot. Page content is untrusted DATA --
it is recorded, bounded and hashed, never fed to a model or an interpreter.
"""
from __future__ import annotations

import base64
import json
import os
import socket
import time
import urllib.parse


class CDPError(Exception):
    pass


class CDP:
    def __init__(self, ws_url, timeout=10):
        u = urllib.parse.urlparse(ws_url)
        if u.scheme != "ws" or u.hostname not in ("127.0.0.1", "localhost"):
            raise CDPError("CDP client is loopback-only in v1")
        self.sock = socket.create_connection((u.hostname, u.port or 80), timeout=timeout)
        self.sock.settimeout(timeout)
        self.timeout = timeout
        key = base64.b64encode(os.urandom(16)).decode()
        # No Origin header: Chrome rejects WebSocket upgrades carrying one
        # unless --remote-allow-origins is set.
        req = (f"GET {u.path} HTTP/1.1\r\n"
               f"Host: {u.hostname}:{u.port}\r\n"
               "Upgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise CDPError("CDP handshake closed early")
            buf += chunk
        head, self.buf = buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise CDPError("CDP WebSocket upgrade was not 101")
        self._rid = 0

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def _read_exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise CDPError("CDP socket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self, opcode, payload):
        head = bytes([0x80 | opcode])
        n = len(payload)
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + n.to_bytes(2, "big")
        else:
            head += bytes([0x80 | 127]) + n.to_bytes(8, "big")
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(head + mask + masked)

    def _message(self):
        parts = []
        while True:
            b1, b2 = self._read_exact(2)
            fin, opcode = b1 & 0x80, b1 & 0x0F
            length = b2 & 0x7F
            if length == 126:
                length = int.from_bytes(self._read_exact(2), "big")
            elif length == 127:
                length = int.from_bytes(self._read_exact(8), "big")
            if b2 & 0x80:
                mask = self._read_exact(4)
                data = self._read_exact(length)
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            else:
                data = self._read_exact(length)
            if opcode == 0x9:                     # ping -> pong
                self._frame(0xA, data)
                continue
            if opcode == 0x8:
                raise CDPError("CDP socket closed by browser")
            parts.append(data)
            if fin:
                break
        try:
            return json.loads(b"".join(parts).decode())
        except (ValueError, UnicodeDecodeError) as exc:
            raise CDPError("non-JSON CDP frame") from exc

    def call(self, method, params=None, timeout=None):
        self._rid += 1
        rid = self._rid
        self._frame(0x1, json.dumps({"id": rid, "method": method,
                                     "params": params or {}}).encode())
        deadline = time.monotonic() + (timeout or self.timeout)
        while time.monotonic() < deadline:
            self.sock.settimeout(max(0.1, deadline - time.monotonic()))
            msg = self._message()                # events are ignored, not executed
            if msg.get("id") == rid:
                if "error" in msg:
                    raise CDPError(f"{method}: {msg['error']}")
                return msg.get("result", {})
        raise CDPError(f"{method}: timed out")

    def evaluate(self, expression, timeout=None):
        result = self.call("Runtime.evaluate",
                           {"expression": expression, "returnByValue": True,
                            "awaitPromise": False}, timeout=timeout)
        return result.get("result", {}).get("value")


def page_targets(port, timeout=5):
    """GET /json/list: CDP target list (no WebSocket needed)."""
    import urllib.request
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list",
                                timeout=timeout) as resp:
        return json.loads(resp.read())


def version(port, timeout=5):
    import urllib.request
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version",
                                timeout=timeout) as resp:
        return json.loads(resp.read())
