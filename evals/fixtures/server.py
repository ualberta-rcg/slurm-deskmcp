#!/usr/bin/env python3
"""Loopback HTML fixture + state service for deterministic desktop tasks.

Standard library only. Run INSIDE the Slurm job:

    python3 -I evals/fixtures/server.py --port "$DESKMCP_FIXTURE_PORT" \
        --run-dir "$RUN_ROOT"

The page's own controls POST to /action, and the MCP connector tool
`browser.fixture_action` uses the same endpoint. /state is what the programmatic
checkers read. There is no LLM judge, no shell, and no writes outside --run-dir.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# v2 app drive: a CVMFS-generated plot PNG is written into --run-dir, then
# displayed by headful Chrome through a fixed, read-only allowlist route.
FILE_ALLOWLIST = frozenset({"gnuplot_check.png", "plot.png"})

HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>adesk fixture ready</title>
<style>body{font:18px sans-serif;margin:40px}input,button{font:18px;padding:6px}
#out{color:#064}</style></head><body>
<h1 id="title">adesk fixture ready</h1>
<input id="name" type="text" placeholder="type here" aria-label="name">
<button id="go" aria-label="Go">Go</button>
<button id="save" aria-label="Save">Save</button>
<button id="csv" aria-label="CSV">CSV</button>
<p id="out">no result</p>
<script>
const post = (kind,target,value)=>fetch('/action',{method:'POST',
  headers:{'Content-Type':'application/json'},
  body:JSON.stringify({kind,target,value})}).then(r=>r.json()).then(s=>{
    document.getElementById('out').textContent = s.out || 'no result';});
document.getElementById('go').onclick=()=>post('submit','go',document.getElementById('name').value);
document.getElementById('save').onclick=()=>post('save','note',document.getElementById('name').value);
document.getElementById('csv').onclick=()=>post('csv','cell',document.getElementById('name').value);
document.getElementById('name').addEventListener('change',e=>post('type','name',e.target.value));
</script></body></html>
"""

# Amazon-SHAPED local mirror of search-result cards, used by mcp/extra_tests.py
# to prove the "browse -> CDP DOM -> find items" path when the whitelisted Squid
# proxy blocks the real site. Items are SYNTHETIC and labeled as such; this is
# never presented as live Amazon content.
MIRROR_ITEMS = (
    ("SYN00001", "Synthetic USB-C Cable 1 m (fixture item 1)"),
    ("SYN00002", "Synthetic USB-C Cable 2 m (fixture item 2)"),
    ("SYN00003", "Synthetic USB-A to USB-C Adapter (fixture item 3)"),
    ("SYN00004", "Synthetic Braided Charging Cable 3 m (fixture item 4)"),
    ("SYN00005", "Synthetic 65 W Charger and Cable Set (fixture item 5)"),
    ("SYN00006", "Synthetic Cable Organiser (fixture item 6)"),
)
AMAZON_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>Amazon-shaped local mirror (synthetic)</title>
<style>body{font:16px sans-serif;margin:24px}.card{border:1px solid #ddd;
padding:10px;margin:8px 0}</style></head><body>
<h1>Amazon-shaped local mirror &mdash; SYNTHETIC fixture items</h1>
<p>Results for "usb cable" (local mirror, not live Amazon)</p>
""" + "\n".join(
    f'<div class="card" data-component-type="s-search-result" data-asin="{asin}">'
    f'<h2>{title}</h2><span class="a-size-base-plus">{title}</span></div>'
    for asin, title in MIRROR_ITEMS) + "\n</body></html>\n"

STATE_NAME = "fixture_state.json"
ALLOWED_TARGETS = frozenset({"name", "go", "note", "cell", ""})
LOCK = threading.Lock()


def initial_state():
    return {"clicks": [], "typed": {}, "submits": [], "out": "no result",
            "files": [], "csv_value": None, "reset_count": 0}


def write_state(run_dir: Path, state: dict):
    path = run_dir / STATE_NAME
    tmp = run_dir / (STATE_NAME + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def read_state(run_dir: Path):
    path = run_dir / STATE_NAME
    if not path.is_file():
        state = initial_state()
        write_state(run_dir, state)
        return state
    return json.loads(path.read_text())


def minimal_pdf(text: str) -> bytes:
    """A single-page PDF whose text is extractable by plain string search."""
    safe = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    content = f"BT /F1 14 Tf 72 720 Td ({safe}) Tj ET\n".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"endstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode() + b"0000000000 65535 f \n"
    for off in offsets[1:]:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    return bytes(out)


def apply_action(kind, target, value, run_dir: Path, state: dict):
    if target not in ALLOWED_TARGETS:
        return {"ok": False, "error": "unknown target"}
    if not re.fullmatch(r"[\w .,\-]{0,200}", value):
        return {"ok": False, "error": "value contains disallowed characters"}
    if kind == "click":
        state["clicks"].append(target or "page")
        state["out"] = f"clicked:{target or 'page'}"
    elif kind == "type":
        state["typed"][target or "name"] = value
        state["out"] = f"typed:{value}"
    elif kind == "submit":
        state["submits"].append({"target": target or "go", "value": value})
        state["out"] = f"submitted:{value}"
    elif kind == "reset":
        fresh = initial_state()
        fresh["reset_count"] = state.get("reset_count", 0) + 1
        state.clear()
        state.update(fresh)
        state["out"] = "reset"
    elif kind == "save":
        p = run_dir / "note.txt"
        p.write_text(value + "\n")
        os.chmod(p, 0o600)
        state["files"].append(p.name)
        state["out"] = f"saved:{value}"
    elif kind == "csv":
        p = run_dir / "sheet.csv"
        p.write_text("item,value\ncell," + value + "\n")
        os.chmod(p, 0o600)
        state["csv_value"] = value
        state["files"].append(p.name)
        state["out"] = f"csv:{value}"
    elif kind == "export_pdf":
        p = run_dir / "fixture.pdf"
        p.write_bytes(minimal_pdf(value or "adesk fixture pdf marker"))
        os.chmod(p, 0o600)
        state["files"].append(p.name)
        state["out"] = f"pdf:{value}"
    else:
        return {"ok": False, "error": "unknown kind"}
    write_state(run_dir, state)
    return {"ok": True, **state}


class Handler(BaseHTTPRequestHandler):
    server_version = "deskmcp-fixture/0.1"
    run_dir: Path = Path(".")

    def log_message(self, fmt, *a):
        pass  # no request bodies or headers in logs

    def _send(self, code, body: bytes, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, HTML.encode(), "text/html; charset=utf-8")
        elif self.path == "/amazon":
            self._send(200, AMAZON_HTML.encode(), "text/html; charset=utf-8")
        elif self.path == "/state":
            with LOCK:
                self._send(200, json.dumps(read_state(self.run_dir)).encode())
        elif self.path == "/health":
            # Ownership echo for jobs/verify_claims.py: a foreign service on a
            # reused loopback port must not make our readiness gate go green.
            claim = os.environ.get("DESKMCP_CLAIM_TOKEN", "")
            self._send(200, json.dumps({"ok": True, "claim": claim}).encode())
        elif self.path.startswith("/file/"):
            name = self.path[len("/file/"):].split("?", 1)[0]
            if name not in FILE_ALLOWLIST:
                self._send(404, b'{"error":"not found"}')
                return
            p = self.run_dir / name
            if not p.is_file() or p.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
                self._send(404, b'{"error":"png not ready"}')
                return
            self._send(200, p.read_bytes()[:4 << 20], "image/png")
        else:
            self._send(404, b'{"error":"not found"}')

    def do_POST(self):
        if self.path != "/action":
            self._send(404, b'{"error":"not found"}')
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n > 8192:
                self._send(413, b'{"error":"too large"}')
                return
            payload = json.loads(self.rfile.read(n) or b"{}")
        except (ValueError, TypeError):
            self._send(400, b'{"error":"bad json"}')
            return
        with LOCK:
            result = apply_action(str(payload.get("kind", "")),
                                  str(payload.get("target", "")),
                                  str(payload.get("value", "")),
                                  self.run_dir, read_state(self.run_dir))
        self._send(200 if result.get("ok") else 400, json.dumps(result).encode())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--run-dir", required=True)
    args = ap.parse_args()
    run_dir = Path(args.run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    Handler.run_dir = run_dir
    with LOCK:
        read_state(run_dir)
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    srv.daemon_threads = True
    print(f"fixture_listening=127.0.0.1:{args.port} run_dir={run_dir}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
