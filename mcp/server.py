#!/usr/bin/env python3
"""Loopback-only Streamable HTTP MCP sidecar for one agent-desktop Slurm job.

Standard library only: CVMFS python needs no extra wheels for this sidecar. It
exposes namespaced tools (desktop.*, browser.*, slurm.*, router.*,
alliance_docs_query) through JSON-RPC POST /mcp, writes a tools.json snapshot
into $RUN_ROOT, and refuses to execute shells or expose credentials.

Run INSIDE the job:
    python3 -I mcp/server.py --port "$MCP_PORT" --run-root "$RUN_ROOT"

No SSE/GET stream in v1: every request gets a single application/json response,
which MCP Streamable HTTP allows. `initialize` returns an Mcp-Session-Id header;
subsequent calls may echo it but v1 does not require it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# -I (isolated mode) does not put the script directory on sys.path; sibling
# modules of the v2 control layer must be found explicitly.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import registry  # noqa: E402

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT / "router"))
from router import RULES as ROLE_RULES, Router as CatalogRouter  # noqa: E402
import providers as provider_conf  # noqa: E402

PROTOCOL_VERSION = "2025-06-18"
SERVER_INFO = {"name": "deskmcp-mcp", "version": "0.1.0"}
MAX_BODY = 1 << 20
HTTP_TIMEOUT = 15

# Mirrors config/guardrails.yml + config/permissions.yml. Deliberately explicit
# in code: no YAML dependency and no chance of a permissive default.
ALLOWED_PREFIXES = ("desktop.", "browser.", "science.", "slurm.", "router.",
                    "image.", "app.")  # v2 capability-gated namespaces
ALLOWED_EXACT = ("alliance_docs_query",)
DENIED_TOOLS = frozenset({"run_shell", "desktop.shell", "slurm.cancel_job"})

SECRET_KEY_RE = re.compile(r"(?i)(authorization|api[_-]?key|token|passwd|password|secret|tyk_key)")
SECRET_VALUE_RE = re.compile(
    r"(?i)(bearer\s+[A-Za-z0-9._\-]{8,}|sk-[A-Za-z0-9._\-]{12,}|"
    r"TYK_KEY\s*=\s*\S+|\b[A-Fa-f0-9]{40,}\b)"
)


def scrub(value):
    """Remove credential-shaped keys/values before anything is logged or returned."""
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if SECRET_KEY_RE.search(str(k)) else scrub(v))
                for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, str):
        return SECRET_VALUE_RE.sub("[REDACTED]", value)
    return value


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def http_json(method, url, payload=None, headers=None, timeout=HTTP_TIMEOUT):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(MAX_BODY)
        return json.loads(raw) if raw else {}


def http_text(method, url, timeout=HTTP_TIMEOUT):
    """CDP /json/activate and /json/close answer with plain text, not JSON."""
    req = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return scrub(resp.read(MAX_BODY).decode(errors="replace")[:2000])


def cdp_url(path: str) -> str:
    port = int(os.environ.get("CDP_PORT", "0"))
    return f"http://127.0.0.1:{port}{path}"


def fixture_url(path: str) -> str:
    port = int(os.environ.get("DESKMCP_FIXTURE_PORT", "0"))
    return f"http://127.0.0.1:{port}{path}"


def run_argv(argv, timeout=10):
    """Fixed argv, no shell=True, no env dump, bounded output."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
        return {"returncode": p.returncode,
                "stdout": scrub(p.stdout[:20000]),
                "stderr": scrub(p.stderr[:4000])}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"returncode": -1, "stdout": "", "stderr": type(exc).__name__}


def unavailable(tool, reason, hint):
    return {"ok": False, "error": "TOOL_UNAVAILABLE", "tool": tool,
            "reason": reason, "hint": hint}


# --- tools -----------------------------------------------------------------

def tool_browser_list_targets(args):
    data = http_json("GET", cdp_url("/json/list"))
    return {"targets": [{"type": t.get("type"), "title": scrub(t.get("title", "")),
                         "url": scrub(t.get("url", "")), "id": t.get("id")}
                        for t in data]}


def tool_browser_open(args):
    url = str(args.get("url", "about:blank"))
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https", "about") or u.scheme == "about" and u.path != "blank":
        return {"ok": False, "error": "only http(s) and about:blank URLs are allowed"}
    # External http(s) is still mediated by Chrome's --proxy-server=squid:3128
    # allowlist; no file://, javascript:, or devtools:// schemes from an agent.
    encoded = urllib.parse.quote(url, safe=":/?=&%#")
    try:
        return {"target": scrub(http_json("PUT", cdp_url("/json/new?" + encoded)))}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "error": f"CDP /json/new returned {exc.code}",
                "hint": "newer Chrome requires PUT, not GET"}


def tool_browser_activate(args):
    tid = str(args.get("id", ""))
    if not re.fullmatch(r"[A-Za-z0-9\-]+", tid):
        return {"ok": False, "error": "invalid target id"}
    response = http_text("GET", cdp_url("/json/activate/" + tid))
    return {"activated": tid, "response": response}


def tool_browser_close(args):
    tid = str(args.get("id", ""))
    if not re.fullmatch(r"[A-Za-z0-9\-]+", tid):
        return {"ok": False, "error": "invalid target id"}
    response = http_text("GET", cdp_url("/json/close/" + tid))
    return {"closed": tid, "response": response}


def tool_browser_fixture_get(args):
    return scrub(http_json("GET", fixture_url("/state")))


def tool_browser_fixture_action(args):
    kind = args.get("kind")
    if kind not in ("click", "type", "submit", "reset", "save", "csv", "export_pdf"):
        return {"ok": False, "error": "unknown fixture action kind"}
    return scrub(http_json("POST", fixture_url("/action"),
                           {"kind": kind, "target": str(args.get("target", "")),
                            "value": str(args.get("value", ""))}))


def tool_desktop_screenshot(args):
    import shutil
    run_root = Path(os.environ.get("RUN_ROOT", "."))
    out_dir = run_root / "screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    if not shutil.which("import") and not shutil.which("xwd"):
        return unavailable("desktop.screenshot", "no import/xwd on this image",
                           "use the CDP/DOM tool ladder or stage imagemagick")
    name = f"step{int(time.time() * 1000)}.png"
    out = out_dir / name
    disp = os.environ.get("DISPLAY", "")
    res = run_argv(["import", "-display", disp, "-window", "root", str(out)], timeout=20)
    if res["returncode"] != 0 or not out.is_file():
        return {"ok": False, "error": "screenshot failed", "detail": res}
    return {"path": str(out), "bytes": out.stat().st_size,
            "sha256": hashlib.sha256(out.read_bytes()).hexdigest()}


def tool_desktop_windows(args):
    import shutil
    disp = os.environ.get("DISPLAY", "")
    if shutil.which("wmctrl"):
        return run_argv(["wmctrl", "-l"], timeout=10)
    if shutil.which("xprop"):
        return run_argv(["xprop", "-display", disp, "-root", "_NET_CLIENT_LIST"], timeout=10)
    return unavailable("desktop.windows", "wmctrl/xprop EWMH helpers missing",
                       "stage xdotool/wmctrl binaries into $SLURM_TMPDIR or use a SIF")


def tool_desktop_input(args):
    import shutil
    if not shutil.which("xdotool"):
        return unavailable(args.get("_tool", "desktop.input"), "xdotool missing on compute image",
                           "use browser.fixture_action / CDP first; stage xdotool for raw clicks")
    kind = args.get("_tool", "")
    disp = os.environ.get("DISPLAY", "")
    base = ["xdotool"]
    if kind == "desktop.click":
        base += ["mousemove", str(int(args.get("x", 0))), str(int(args.get("y", 0))), "click", "1"]
    elif kind == "desktop.type":
        base += ["type", "--clearmodifiers", str(args.get("text", ""))[:500]]
    elif kind == "desktop.key":
        base += ["key", str(args.get("key", ""))[:60]]
    elif kind == "desktop.scroll":
        base += ["click", "--repeat", str(min(abs(int(args.get("amount", 1))), 20)),
                 "5" if int(args.get("amount", 1)) > 0 else "4"]
    else:
        return {"ok": False, "error": "unknown input tool"}
    res = run_argv(base, timeout=10)
    res.setdefault("display", disp)
    return res


def tool_desktop_a11y_tree(args):
    typelibs = ["/usr/lib/x86_64-linux-gnu/girepository-1.0/Atspi-2.0.typelib",
                "/usr/lib64/girepository-1.0/Atspi-2.0.typelib"]
    if any(Path(p).is_file() for p in typelibs):
        return {"ok": False, "error": "AT-SPI adapter not implemented in v1",
                "hint": "Atspi-2.0.typelib exists; wire a gi.repository.Atspi adapter"}
    return unavailable("desktop.a11y_tree", "no Atspi-2.0 typelib on this image",
                       "CDP/DOM readback is the v1 structured path")


def tool_slurm_job_status(args):
    jid = str(args.get("job_id", os.environ.get("SLURM_JOB_ID", "")))
    if not re.fullmatch(r"[0-9_]+", jid):
        return {"ok": False, "error": "invalid job id"}
    return run_argv(["sacct", "-j", jid, "-P", "-n",
                     "-o", "JobID,State,Elapsed,AllocCPUS,ReqMem,MaxRSS"], timeout=15)


def tool_slurm_queue_status(args):
    return run_argv(["squeue", "-h", "-o", "%.18i %.9P %.8j %.2t %.10M %R"], timeout=15)


def tool_router_list_capabilities(args):
    path = Path(os.environ.get("RUN_ROOT", ".")) / "catalog.json"
    if not path.is_file():
        return {"ok": False, "error": "catalog.json not present",
                "hint": "run router/catalog.py in the job first"}
    catalog = json.loads(path.read_text())
    entries = catalog.get("models", catalog) if isinstance(catalog, dict) else catalog
    index = {}
    for e in entries:
        caps = e.get("capabilities", {}) or {}
        for cap, on in caps.items():
            if on:
                index.setdefault(cap, []).append(e.get("id"))
    return {"capabilities": index, "model_count": len(entries)}


def _router():
    """One ranker for MCP and the agent loop; never a duplicate sort."""
    path = Path(os.environ.get("RUN_ROOT", ".")) / "catalog.json"
    if not path.is_file():
        return None, {"ok": False, "error": "catalog.json not present",
                      "hint": "run router/catalog.py in the job first"}
    catalog = json.loads(path.read_text())
    provs, defaults = provider_conf.load()
    return CatalogRouter(catalog, providers=provs, defaults=defaults,
                         external_calls=provider_conf.external_calls({"defaults": defaults})), {}


def tool_router_select(args):
    role = str(args.get("role", "planning"))
    r, err = _router()
    if r is None:
        return err
    e = r.select(role)
    if not e:
        return {"ok": False, "error": "no capability-equivalent model", "role": role}
    return {"role": role, "id": e.get("id"),
            "endpoint": r.endpoint_for(e)["endpoint"],
            "context_window": e.get("context_window"), "ready": e.get("ready")}


def tool_router_list_providers(args):
    r, _ = _router()
    provs, _ = provider_conf.load()
    return {"ok": True, "providers": provider_conf.redacted_view(provs),
            "external_calls": provider_conf.external_calls(),
            "catalog_present": r is not None}


def tool_router_cost_split(args):
    _r, _ = _router()
    provs, defaults = provider_conf.load()
    role = str(args.get("role", "control"))
    r = CatalogRouter({"models": []}, providers=provs, defaults=defaults) \
        if _r is None else _r
    return {"ok": True, "cost_split": provider_conf.cost_split(defaults),
            "role": role, "routes": r.fallback_routes(role, limit=6)}


def tool_router_report(args):
    r, err = _router()
    if r is None:
        return err
    cost = Path(os.environ.get("RUN_ROOT", ".")) / "cost.json"
    rows = []
    if cost.is_file():
        try:
            rows = json.loads(cost.read_text())
        except ValueError:
            rows = []
    return {"ok": True, "frontier": r.select_frontier(),
            "providers": provider_conf.redacted_view(r.providers),
            "roles": sorted(ROLE_RULES),
            "routes": {role: r.fallback_routes(role, limit=3)
                       for role in ("planning", "control", "perception", "summarize")},
            "cost_calls": len(rows)}


def tool_alliance_docs_query(args):
    question = str(args.get("question", ""))[:500]
    top_n = max(1, min(int(args.get("top_n", 5)), 10))
    try:
        data = http_json("POST", "https://docs-api.vulcan.alliancecan.ca/query",
                         {"question": question, "top_n": top_n}, timeout=30)
    except (OSError, urllib.error.HTTPError) as exc:
        return {"ok": False, "error": type(exc).__name__,
                "hint": "docs RAG is on-cluster but may be rate limited"}
    if isinstance(data, dict):
        items = data.get("results", data.get("answer", data))
    else:
        items = data
    return {"answer": scrub(items)}


TOOL_SPECS = [
    ("browser.list_targets", "List headful Chrome CDP targets (type/title/url/id).",
     {"type": "object", "properties": {}}),
    ("browser.open", "Open a URL in a new Chrome tab (CDP /json/new).",
     {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}),
    ("browser.activate", "Activate a CDP target by id.",
     {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}),
    ("browser.close", "Close a CDP target by id.",
     {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}),
    ("browser.fixture_get", "Read the loopback fixture's JSON state (CDP/DOM ladder).",
     {"type": "object", "properties": {}}),
    ("browser.fixture_action", "Drive the fixture via its connector endpoint (no raw pixels).",
     {"type": "object", "properties": {"kind": {"type": "string",
      "enum": ["click", "type", "submit", "reset", "save", "csv", "export_pdf"]},
      "target": {"type": "string"}, "value": {"type": "string"}}, "required": ["kind"]}),
    ("desktop.screenshot", "Capture the X root window to $RUN_ROOT/screenshots; returns path + sha256.",
     {"type": "object", "properties": {}}),
    ("desktop.windows", "List EWMH windows if wmctrl/xprop exist.",
     {"type": "object", "properties": {}}),
    ("desktop.a11y_tree", "AT-SPI accessibility tree (v1 reports availability only).",
     {"type": "object", "properties": {}}),
    ("desktop.click", "Raw XTEST click at x,y (xdotool; fallback only).",
     {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}},
      "required": ["x", "y"]}),
    ("desktop.type", "Raw XTEST typing (xdotool; fallback only).",
     {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}),
    ("desktop.key", "Raw XTEST key press (xdotool; fallback only).",
     {"type": "object", "properties": {"key": {"type": "string"}}, "required": ["key"]}),
    ("desktop.scroll", "Raw XTEST wheel (xdotool; fallback only).",
     {"type": "object", "properties": {"amount": {"type": "integer"}}, "required": ["amount"]}),
    ("slurm.job_status", "Read-only sacct status for a job id.",
     {"type": "object", "properties": {"job_id": {"type": "string"}}}),
    ("slurm.queue_status", "Read-only squeue snapshot.",
     {"type": "object", "properties": {}}),
    ("router.list_capabilities", "Capability index from the job's sanitized Aleph catalog.",
     {"type": "object", "properties": {}}),
    ("router.select", "Pick a model for a role via the shared router ranker.",
     {"type": "object", "properties": {"role": {"type": "string"}}, "required": ["role"]}),
    ("router.list_providers", "Redacted runtime provider config (env names only).",
     {"type": "object", "properties": {}}),
    ("router.cost_split", "Weighted cost-split routes for a role (no credentials).",
     {"type": "object", "properties": {"role": {"type": "string"}}}),
    ("router.report", "Routes, frontier gate and cost-call count for other AIs.",
     {"type": "object", "properties": {}}),
    ("alliance_docs_query", "Credential-free on-cluster Alliance docs RAG query.",
     {"type": "object", "properties": {"question": {"type": "string"},
      "top_n": {"type": "integer"}}, "required": ["question"]}),
]

DISPATCH = {
    "browser.list_targets": tool_browser_list_targets,
    "browser.open": tool_browser_open,
    "browser.activate": tool_browser_activate,
    "browser.close": tool_browser_close,
    "browser.fixture_get": tool_browser_fixture_get,
    "browser.fixture_action": tool_browser_fixture_action,
    "desktop.screenshot": tool_desktop_screenshot,
    "desktop.windows": tool_desktop_windows,
    "desktop.a11y_tree": tool_desktop_a11y_tree,
    "desktop.click": lambda a: tool_desktop_input({**a, "_tool": "desktop.click"}),
    "desktop.type": lambda a: tool_desktop_input({**a, "_tool": "desktop.type"}),
    "desktop.key": lambda a: tool_desktop_input({**a, "_tool": "desktop.key"}),
    "desktop.scroll": lambda a: tool_desktop_input({**a, "_tool": "desktop.scroll"}),
    "slurm.job_status": tool_slurm_job_status,
    "slurm.queue_status": tool_slurm_queue_status,
    "router.list_capabilities": tool_router_list_capabilities,
    "router.select": tool_router_select,
    "router.list_providers": tool_router_list_providers,
    "router.cost_split": tool_router_cost_split,
    "router.report": tool_router_report,
    "alliance_docs_query": tool_alliance_docs_query,
}

TOOLS = [{"name": n, "description": d, "inputSchema": s} for n, d, s in TOOL_SPECS]


def allowed(name: str) -> bool:
    return (name in DENIED_TOOLS) is False and (
        name in ALLOWED_EXACT or name.startswith(ALLOWED_PREFIXES))


def dispatch(name, args):
    if not allowed(name):
        return {"ok": False, "error": "TOOL_DENIED",
                "reason": "not in config/guardrails.yml allowlist"}
    fn = DISPATCH.get(name)
    if fn is None:
        return {"ok": False, "error": "TOOL_UNKNOWN", "tool": name}
    try:
        result = fn(scrub(args or {}))
    except Exception as exc:                       # keep the sidecar alive
        result = {"ok": False, "error": type(exc).__name__, "detail": scrub(str(exc))}
    return scrub(result)


class Handler(BaseHTTPRequestHandler):
    server_version = "deskmcp-mcp/0.1"
    token = None

    def log_message(self, fmt, *a):
        # Never log headers, Authorization, or request bodies.
        sys.stderr.write("[mcp] %s %s\n" % (self.command, self.path))

    def _reply(self, obj, status=200, extra=None):
        body = json.dumps(obj, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        if not self.token:
            return True
        hdr = self.headers.get("Authorization", "")
        return secrets.compare_digest(hdr, "Bearer " + self.token)

    def do_GET(self):
        if self.path.rstrip("/") == "/health":
            # Ownership echo for jobs/verify_claims.py (no secret, loopback only).
            self._reply({"ok": True, "tools": len(registry.tools_list()),
                         "claim": os.environ.get("DESKMCP_CLAIM_TOKEN", "")})
        else:
            self._reply({"error": "v1 has no SSE/GET stream; POST /mcp"}, 405)

    def do_POST(self):
        if self.path.rstrip("/") != "/mcp":
            self._reply({"error": "not found"}, 404)
            return
        if not self._authorized():
            self._reply({"error": "unauthorized"}, 401)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > MAX_BODY:
                self._reply({"jsonrpc": "2.0", "error": {"code": -32600,
                            "message": "body too large"}}, 413)
                return
            msg = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, TypeError):
            self._reply({"jsonrpc": "2.0", "error": {"code": -32700,
                        "message": "parse error"}}, 400)
            return
        rid, method = msg.get("id"), msg.get("method", "")
        if method.startswith("notifications/"):
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if method == "initialize":
            sid = secrets.token_hex(16)
            result = {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}},
                      "serverInfo": SERVER_INFO}
            self._reply({"jsonrpc": "2.0", "id": rid, "result": result},
                        extra={"Mcp-Session-Id": sid})
            return
        if method == "tools/list":
            self._reply({"jsonrpc": "2.0", "id": rid,
                         "result": {"tools": registry.tools_list()}})
            return
        if method == "tools/call":
            params = msg.get("params", {}) or {}
            name, args = params.get("name", ""), params.get("arguments", {}) or {}
            result = registry.dispatch(name, args)
            content = [{"type": "text", "text": json.dumps(result, default=str)}]
            self._reply({"jsonrpc": "2.0", "id": rid,
                         "result": {"content": content,
                                    "isError": bool(result.get("ok") is False)}})
            return
        self._reply({"jsonrpc": "2.0", "id": rid,
                     "error": {"code": -32601, "message": "method not found"}})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    ap.add_argument("--token-file", default=os.environ.get("DESKMCP_MCP_TOKEN_FILE", ""))
    ap.add_argument("--dump-tools", default="")
    args = ap.parse_args()

    visible = registry.tools_list()
    if args.dump_tools:
        Path(args.dump_tools).write_text(json.dumps(visible, indent=2) + "\n")
        print(f"tools_json={args.dump_tools} count={len(visible)}")
        return 0

    run_root = Path(args.run_root)
    run_root.mkdir(parents=True, exist_ok=True)
    tools_path = run_root / "tools.json"
    tools_path.write_text(json.dumps(visible, indent=2) + "\n")
    caps = registry.write_capabilities(run_root)
    print(f"CAPABILITIES_RESULT groups={','.join(caps['enabled_groups'])} "
          f"tools={caps['tool_count']} out={run_root / 'capabilities.json'}")

    if args.token_file:
        Handler.token = Path(args.token_file).read_text().strip()
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    srv.daemon_threads = True
    print(f"mcp_listening=127.0.0.1:{args.port} tools={len(visible)} snapshot={tools_path}",
          flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
