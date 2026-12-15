#!/usr/bin/env python3
"""Capability-gated MCP tool registry shared by ALL transports (ood-api rule).

Disabled capability groups are left out of `tools/list` ENTIRELY rather than
listed and refused. Unknown capability names fail closed. Every transport
(loopback /mcp, stdio, node-local Unix socket) uses these same specs, dispatch,
ALLOWED_PREFIXES and DENIED_TOOLS so another AI sees one contract.

    DESKMCP_CAPABILITIES=core,xtest,cdp,images,a11y    # default, apps off
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

_READY_CACHE = {"ts": 0.0, "doc": None}
READY_TTL = 60

DEFAULT_GROUPS = ("core", "xtest", "cdp", "images", "a11y")
GROUPS = frozenset(DEFAULT_GROUPS + ("apps",))
ANNOTATIONS = {
    "ro": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True,
           "openWorldHint": False},
    "side": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False,
             "openWorldHint": False},
    "launch": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False,
               "openWorldHint": False},
}

# name, description, inputSchema, group, annotation key, handler name
SPECS = [
    ("desktop.geometry", "X root geometry for absolute pixel coordinates.",
     {"type": "object", "properties": {}}, "xtest", "ro", "x11_geometry"),
    ("desktop.move", "Move the pointer with XTEST (absolute X root pixels).",
     {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}},
      "required": ["x", "y"]}, "xtest", "side", "x11_move"),
    ("desktop.drag", "Drag with XTEST from (x1,y1) to (x2,y2).",
     {"type": "object", "properties": {k: {"type": "integer"} for k in
      ("x1", "y1", "x2", "y2")}, "required": ["x1", "y1", "x2", "y2"]},
     "xtest", "side", "x11_drag"),
    ("desktop.batch", "Run <=32 bounded desktop actions in one call.",
     {"type": "object", "properties": {"actions": {"type": "array"}},
      "required": ["actions"]}, "xtest", "side", "x11_batch"),
    ("desktop.windows", "EWMH window list with titles and X geometry.",
     {"type": "object", "properties": {}}, "xtest", "ro", "x11_windows"),
    ("desktop.activate", "Raise and focus an EWMH window id (0x...); returns its geometry.",
     {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
     "xtest", "side", "x11_activate"),
    ("desktop.a11y_element", "One indexed AT-SPI element from a snapshot.",
     {"type": "object", "properties": {"snapshot_id": {"type": "string"},
      "index": {"type": "integer"}}, "required": ["snapshot_id", "index"]},
     "a11y", "ro", "a11y_element"),
    ("browser.navigate", "Navigate a Chrome target; real URL readback, never about:blank.",
     {"type": "object", "properties": {"url": {"type": "string"},
      "id": {"type": "string"}}, "required": ["url"]}, "cdp", "side", "browser_navigate"),
    ("browser.snapshot", "DOM snapshot with refs e0..eN and a snapshot_id.",
     {"type": "object", "properties": {"id": {"type": "string"}}},
     "cdp", "ro", "browser_snapshot"),
    ("browser.dom", "Bounded live DOM observation (title, URL, nodes, headings).",
     {"type": "object", "properties": {"id": {"type": "string"}}},
     "cdp", "ro", "browser_dom"),
    ("browser.click", "Click a snapshot ref or absolute page x,y through CDP Input.",
     {"type": "object", "properties": {"ref": {"type": "string"},
      "snapshot_id": {"type": "string"}, "id": {"type": "string"},
      "x": {"type": "integer"}, "y": {"type": "integer"}}}, "cdp", "side", "browser_click"),
    ("browser.type", "Insert text into the focused element via CDP Input.insertText.",
     {"type": "object", "properties": {"text": {"type": "string"},
      "id": {"type": "string"}}, "required": ["text"]}, "cdp", "side", "browser_type"),
    ("browser.key", "Dispatch a key down/up pair through CDP Input.",
     {"type": "object", "properties": {"key": {"type": "string"},
      "id": {"type": "string"}}}, "cdp", "side", "browser_key"),
    ("browser.screenshot", "Page.captureScreenshot to a 0600 PNG in $RUN_ROOT/screenshots.",
     {"type": "object", "properties": {"id": {"type": "string"}}},
     "cdp", "ro", "browser_screenshot"),
    ("image.capture", "Capture the X root (or Chrome page) to a 0600 PNG.",
     {"type": "object", "properties": {"source": {"type": "string",
      "enum": ["screen", "browser"]}}}, "images", "ro", "image_capture"),
    ("image.scale", "Scale a run-owned PNG to XGA/WXGA and return coordinate mapping.",
     {"type": "object", "properties": {"path": {"type": "string"},
      "preset": {"type": "string", "enum": ["xga", "wxga", "native"]}},
      "required": ["path"]}, "images", "ro", "image_scale"),
    ("image.som", "Set-of-Marks overlay from DOM/a11y rects (DESKMCP_SOM=1 only).",
     {"type": "object", "properties": {"path": {"type": "string"},
      "rects": {"type": "array"}}, "required": ["path"]}, "images", "side", "image_som"),
    ("image.content", "Bounded PNG content block for an image-capable model (on-cluster only).",
     {"type": "object", "properties": {"path": {"type": "string"}},
      "required": ["path"]}, "images", "ro", "image_content"),
    ("app.list", "Allowlisted applications and their availability.",
     {"type": "object", "properties": {}}, "apps", "ro", "app_list"),
    ("app.launch", "Launch an allowlisted app with fixed argv; returns its owned PID.",
     {"type": "object", "properties": {"name": {"type": "string"}},
      "required": ["name"]}, "apps", "launch", "app_launch"),
    ("app.state", "PID liveness and EWMH windows for launched apps.",
     {"type": "object", "properties": {"pid": {"type": "integer"}}},
     "apps", "ro", "app_state"),
]

# Base tools whose v1 implementations were stubs/ToolUnavailable; overridden by
# the XTEST / AT-SPI backends when their capability group is enabled.
OVERRIDES = {
    "desktop.click": ("xtest", "x11_click"),
    "desktop.type": ("xtest", "x11_type"),
    "desktop.key": ("xtest", "x11_key"),
    "desktop.scroll": ("xtest", "x11_scroll"),
    "desktop.a11y_tree": ("a11y", "a11y_tree"),
}


def configured_groups():
    raw = os.environ.get("DESKMCP_CAPABILITIES", "")
    names = tuple(n.strip() for n in raw.split(",") if n.strip()) if raw else DEFAULT_GROUPS
    if not set(names) <= GROUPS:
        return frozenset({"core"}), [n for n in names if n not in GROUPS]
    return frozenset(names), []


def doctors():
    """Readiness per capability group; a failing doctor hides that group."""
    out = {"core": {"ready": True, "backend": "stdlib MCP sidecar"}}
    try:
        import x11
        out["xtest"] = x11.doctor()
    except Exception as exc:
        out["xtest"] = {"ready": False, "error": type(exc).__name__}
    try:
        import browser
        out["cdp"] = browser.doctor()
    except Exception as exc:
        out["cdp"] = {"ready": False, "error": type(exc).__name__}
    try:
        import images
        out["images"] = images.doctor()
    except Exception as exc:
        out["images"] = {"ready": False, "error": type(exc).__name__}
    try:
        import a11y
        out["a11y"] = a11y.doctor()
    except Exception as exc:
        out["a11y"] = {"ready": False, "error": type(exc).__name__}
    try:
        import apps
        out["apps"] = apps.doctor()
    except Exception as exc:
        out["apps"] = {"ready": False, "error": type(exc).__name__}
    return out


def enabled_groups():
    configured, unknown = configured_groups()
    now = time.monotonic()
    if _READY_CACHE["doc"] is None or now - _READY_CACHE["ts"] > READY_TTL:
        _READY_CACHE["doc"] = doctors()
        _READY_CACHE["ts"] = now
    ready = _READY_CACHE["doc"]
    return frozenset(g for g in configured if ready.get(g, {}).get("ready")), unknown, ready


def tools_list():
    """Base tools + enabled extras, with ToolAnnotations; never listed-and-refused."""
    import server  # lazy: server imports registry at module load
    groups, _, _ = enabled_groups()
    specs = {t["name"]: dict(t) for t in server.TOOLS}
    for name, desc, schema, group, ann, _ in SPECS:
        if group in groups:
            specs[name] = {"name": name, "description": desc,
                           "inputSchema": schema, "annotations": ANNOTATIONS[ann]}
    for name, (group, _) in OVERRIDES.items():
        if group not in groups and name in specs:
            del specs[name]          # absent, not refused
        elif name in specs:
            specs[name]["description"] += " (v2 XTEST/AT-SPI backend)"
    return [specs[k] for k in sorted(specs)]


def handle(handler, args):
    if handler == "x11_geometry":
        import x11
        return {"ok": True, **x11.geometry()}
    if handler.startswith("x11_"):
        import x11
        kind = handler[4:]
        if kind == "windows":
            return x11.windows()
        if kind == "activate":
            return x11.activate(args)
        if kind == "batch":
            return x11.batch(args.get("actions", []))
        return x11.action(kind, args)
    if handler == "a11y_tree":
        import a11y
        return a11y.tree(args)
    if handler == "a11y_element":
        import a11y
        item = a11y.element(str(args.get("snapshot_id", "")), args.get("index", -1))
        return {"ok": item is not None, "element": item}
    if handler.startswith("browser_"):
        import browser
        fn = {"browser_navigate": browser.navigate,
              "browser_snapshot": browser.snapshot,
              # read_dom's first positional arg is an existing CDP connection.
              "browser_dom": lambda a: browser.read_dom(target_id=a.get("id") or None),
              "browser_click": browser.click, "browser_type": browser.type_text,
              "browser_key": browser.key,
              "browser_screenshot": browser.screenshot}[handler]
        return fn(args)
    if handler.startswith("image_"):
        import images
        return {"image_capture": images.capture, "image_scale": images.scale,
                "image_som": images.som, "image_content": images.content}[handler](args)
    if handler.startswith("app_"):
        import apps
        return {"app_list": apps.list_apps, "app_launch": apps.launch,
                "app_state": apps.state}[handler](args)
    return {"ok": False, "error": "TOOL_UNKNOWN", "handler": handler}


def dispatch(name, args):
    """One dispatch for every transport; returns a scrubbed result dict."""
    import server
    groups, _, _ = enabled_groups()
    handler = None
    for n, desc, schema, group, ann, h in SPECS:
        if n == name:
            if group not in groups:
                return {"ok": False, "error": "TOOL_UNKNOWN", "tool": name}
            handler = h
            break
    if handler is None and name in OVERRIDES:
        group, h = OVERRIDES[name]
        if group not in groups:
            return {"ok": False, "error": "TOOL_UNKNOWN", "tool": name}
        handler = h
    if handler is None:
        return server.dispatch(name, args)   # base tools + DENIED_TOOLS gate
    if not server.allowed(name):
        return {"ok": False, "error": "TOOL_DENIED", "tool": name}
    try:
        result = handle(handler, server.scrub(args or {}))
    except Exception as exc:              # keep the sidecar alive
        result = {"ok": False, "error": type(exc).__name__,
                  "detail": server.scrub(str(exc))[:400]}
    return server.scrub(result)


def write_capabilities(run_root=None):
    """capabilities.json (0600): visible tools, groups, readiness, annotations."""
    groups, unknown, ready = enabled_groups()
    doc = {"protocol": "2025-06-18", "configured": list(configured_groups()[0]),
           "unknown_capability_names": unknown, "enabled_groups": sorted(groups),
           "disabled_groups": sorted(GROUPS - groups),
           "tool_count": len(tools_list()), "tools": tools_list(),
           "readiness": ready, "listener": "loopback_or_stdio_or_unix_only",
           "shell_tools_denied": True}
    p = Path(run_root or os.environ.get("RUN_ROOT", ".")) / "capabilities.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    os.chmod(p, 0o600)
    return doc


def doctor():
    groups, unknown, ready = enabled_groups()
    return {"ready": bool(groups) and not unknown and ready.get("core", {}).get("ready"),
            "enabled_groups": sorted(groups), "unknown_capability_names": unknown,
            "tool_count": len(tools_list()), "readiness": ready}
