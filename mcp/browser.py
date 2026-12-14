#!/usr/bin/env python3
"""CDP/DOM control ladder for the headful Chrome in one agent-desktop job.

Standard library only; builds on mcp/cdp.py. Adapted surface: playwright-mcp's
snapshot-with-refs, claude-quickstarts' DOM scripts, OSWorld's DOM observation.
Page/screen/a11y text is untrusted DATA: bounded, scrubbed, hashed in events.

    browser.navigate {"url": "..."}       # real URL readback, never about:blank
    browser.snapshot {}                   # refs e0..eN + snapshot_id
    browser.click {"ref": "e3"} | {"x":..,"y":..}
    browser.type {"text": "..."}  /  browser.key {"key": "Enter"}
    browser.screenshot {}                 # PNG path/bytes/sha256
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from cdp import CDP, CDPError, page_targets, version
from client import scrub

MAX_NODES = 120
MAX_TEXT = 4000
READ_ATTEMPTS = 8
def cdp_port():
    return int(os.environ.get("CDP_PORT", "0"))
_SNAPSHOTS: dict[str, dict] = {}
# The last target this MCP sidecar navigated. Without it, tools called without
# an explicit id operated on /json/list's "last" page -- which in a multi-target
# Chrome is often a different tab (2985971: mirror snapshot saw the fixture tab).
_ACTIVE_ID = ""

SNAPSHOT_EXPR = r"""(() => {
  const pick = (e) => (e.innerText || e.textContent || '').trim().replace(/\s+/g, ' ');
  const sels = 'a,button,input,textarea,select,[role=button],[contenteditable=true],h1,h2,h3,[data-asin]';
  const nodes = [];
  for (const el of Array.from(document.querySelectorAll(sels)).slice(0, 120)) {
    const r = el.getBoundingClientRect();
    nodes.push({tag: el.tagName.toLowerCase(), role: el.getAttribute('role') || '',
                text: pick(el).slice(0, 160), ref_hint: el.id || el.getAttribute('name') || '',
                x: Math.round(r.left + r.width/2), y: Math.round(r.top + r.height/2),
                w: Math.round(r.width), h: Math.round(r.height),
                asin: el.getAttribute('data-asin') || ''});
  }
  return {title: (document.title || '').slice(0, 200), url: location.href.slice(0, 300),
          ready_state: document.readyState,
          body_bytes: document.body ? document.body.innerText.length : 0,
          body_head: document.body ? document.body.innerText.slice(0, 400) : '',
          headings: Array.from(document.querySelectorAll('h1,h2,h3'))
                     .map(pick).filter(Boolean).slice(0, 8), nodes: nodes};
})()"""


def _target(target_id=None):
    pages = [t for t in page_targets(cdp_port()) if t.get("type") == "page" and
             t.get("webSocketDebuggerUrl")]
    if target_id:
        pages = [t for t in pages if t.get("id") == target_id]
    elif _ACTIVE_ID:
        active = [t for t in pages if t.get("id") == _ACTIVE_ID]
        if active:
            pages = active
    if not pages:
        raise CDPError("no CDP page target")
    return pages[-1]


def connect(target_id=None, timeout=8):
    return CDP(_target(target_id)["webSocketDebuggerUrl"], timeout=timeout)


def read_dom(c=None, target_id=None):
    """One bounded DOM observation; about:blank is never treated as success."""
    own = c is None
    c = c or connect(target_id)
    try:
        dom = c.evaluate(SNAPSHOT_EXPR, timeout=8) or {}
        return scrub({"title": dom.get("title", ""), "url": dom.get("url", ""),
                      "ready_state": dom.get("ready_state", ""),
                      "body_bytes": dom.get("body_bytes", 0),
                      "body_head": str(dom.get("body_head", ""))[:400],
                      "headings": dom.get("headings", [])[:8],
                      "nodes": dom.get("nodes", [])[:MAX_NODES]})
    finally:
        if own:
            c.close()


def _url_ok(dom, wanted=None):
    url = str(dom.get("url", ""))
    if not url or url == "about:blank" or url.startswith("chrome-error://"):
        return False
    if wanted and urllib.parse.urlparse(url).geturl() != urllib.parse.urlparse(wanted).geturl():
        return False
    return True


def navigate(args):
    url = str(args.get("url", ""))
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https"):
        return {"ok": False, "error": "only http(s) URLs are allowed"}
    tid = str(args.get("id", ""))
    if tid:
        # Page.navigate on a just-opened target can time out at the socket layer
        # (2983165): isolate each attempt, then verify the live DOM anyway.
        for _ in range(3):
            try:
                c = connect(tid, timeout=5)
                try:
                    c.call("Page.navigate", {"url": url}, timeout=4)
                finally:
                    c.close()
                break
            except (CDPError, OSError, ValueError, TimeoutError):
                continue
    else:
        encoded = urllib.parse.quote(url, safe=":/?=&%#")
        req = urllib.request.Request(f"http://127.0.0.1:{cdp_port()}/json/new?{encoded}",
                                     method="PUT")
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                target = json.loads(r.read())
            tid = str(target.get("id", ""))
        except (OSError, ValueError) as exc:
            return {"ok": False, "error": type(exc).__name__, "hint": "CDP /json/new"}
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{cdp_port()}/json/activate/{tid}",
                                   timeout=5).read()
        except OSError:
            pass
    dom, attempts, err = {}, 0, ""
    for attempts in range(1, READ_ATTEMPTS + 1):
        try:
            dom = read_dom(target_id=tid or None)
            if _url_ok(dom, url if u.netloc.startswith("127.0.0.1") else None):
                break
        except (CDPError, OSError, ValueError, TimeoutError) as exc:
            err = type(exc).__name__
        time.sleep(0.5)
    ok = _url_ok(dom, url if u.netloc.startswith("127.0.0.1") else None)
    global _ACTIVE_ID
    if ok:
        _ACTIVE_ID = tid
    return {"ok": ok, "target_id": tid, "url": dom.get("url", ""),
            "title": dom.get("title", ""), "attempts": attempts,
            "error": "" if ok else (err or "dom_not_loaded"),
            "body_bytes": dom.get("body_bytes", 0)}


def snapshot(args):
    tid = str(args.get("id", ""))
    dom = read_dom(target_id=tid or None)
    if not _url_ok(dom):
        return {"ok": False, "error": "about:blank or no DOM", "url": dom.get("url", "")}
    sid = hashlib.sha256((str(time.time_ns()) + dom.get("url", "")).encode()).hexdigest()[:16]
    refs = {}
    nodes = []
    for i, n in enumerate(dom.get("nodes", [])[:MAX_NODES]):
        ref = f"e{i}"
        refs[ref] = {"x": n.get("x", 0), "y": n.get("y", 0),
                     "tag": n.get("tag", ""), "text": str(n.get("text", ""))[:160]}
        nodes.append({**n, "ref": ref})
    _SNAPSHOTS[sid] = {"id": tid, "refs": refs, "ts": time.time()}
    for old in list(_SNAPSHOTS)[:-8]:        # bounded memory, newest 8 snapshots
        _SNAPSHOTS.pop(old, None)
    return {"ok": True, "snapshot_id": sid, "url": dom.get("url", ""),
            "title": dom.get("title", ""), "headings": dom.get("headings", []),
            "elements": nodes, "element_count": len(nodes)}


def _resolve(args):
    ref = str(args.get("ref", ""))
    if ref:
        sid = str(args.get("snapshot_id", ""))
        snaps = [_SNAPSHOTS[sid]] if sid in _SNAPSHOTS else list(_SNAPSHOTS.values())[-1:]
        for s in snaps:
            if ref in s["refs"]:
                return s["id"], s["refs"][ref]["x"], s["refs"][ref]["y"]
        raise CDPError("unknown or expired snapshot ref")
    return str(args.get("id", "")), int(args.get("x", 0)), int(args.get("y", 0))


def click(args):
    tid, x, y = _resolve(args)
    c = connect(tid or None)
    try:
        for kind in ("mousePressed", "mouseReleased"):
            c.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y,
                    "button": "left", "clickCount": 1}, timeout=6)
    finally:
        c.close()
    return {"ok": True, "clicked": [x, y], "target_id": tid}


def type_text(args):
    tid = str(args.get("id", ""))
    text = str(args.get("text", ""))[:MAX_TEXT]
    c = connect(tid or None)
    try:
        c.call("Input.insertText", {"text": text}, timeout=6)
    finally:
        c.close()
    return {"ok": True, "typed_chars": len(text)}


def key(args):
    mapping = {"Enter": ("Enter", 13), "Return": ("Enter", 13), "Tab": ("Tab", 9),
               "Escape": ("Escape", 27), "Backspace": ("Backspace", 8),
               "BackSpace": ("Backspace", 8), "space": (" ", 32)}
    name = str(args.get("key", "Enter"))[:40]
    k, code = mapping.get(name, (name, 0))
    c = connect(str(args.get("id", "")) or None)
    try:
        for kind in ("keyDown", "keyUp"):
            c.call("Input.dispatchKeyEvent", {"type": kind, "key": k,
                    "windowsVirtualKeyCode": code}, timeout=6)
    finally:
        c.close()
    return {"ok": True, "key": k}


def screenshot(args):
    tid = str(args.get("id", ""))
    scale = float(args.get("scale", 1))
    c = connect(tid or None)
    try:
        res = c.call("Page.captureScreenshot", {"format": "png"}, timeout=12)
    finally:
        c.close()
    raw = base64.b64decode(res.get("data", ""), validate=False)
    out = Path(os.environ.get("RUN_ROOT", ".")) / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"browser_{int(time.time() * 1000)}.png"
    p.write_bytes(raw)
    os.chmod(p, 0o600)
    return {"ok": bool(raw), "path": str(p), "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(), "scale": scale,
            "url": read_dom(target_id=tid or None).get("url", "")}


def doctor():
    try:
        v = version(cdp_port())
        return {"ready": True, "browser": v.get("Browser", ""),
                "protocol": v.get("Protocol-Version", ""),
                "page_targets": len(page_targets(cdp_port()))}
    except (OSError, ValueError) as exc:
        return {"ready": False, "error": type(exc).__name__}
