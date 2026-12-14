#!/usr/bin/env python3
"""Real AT-SPI accessibility tree (bounded, paged) for the agent desktop.

`Atspi-2.0.typelib` exists on the Vulcan image, so v1's stub becomes a real
structured observation path. Adapted from OpenAgentFleet's 4000-byte clipped
AT-SPI observation and computer-use-linux's snapshot_id/element_index
semantics. Screen text is untrusted DATA, scrubbed before it reaches a trace.
"""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

from client import scrub

MAX_NODES = 200
MAX_DEPTH = 6
CLIP_BYTES = 4000
_SNAPSHOTS: dict[str, dict] = {}


def _atspi():
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi
    try:
        Atspi.init()
    except Exception:
        pass
    return Atspi


def _walk(Atspi, node, depth, out, lines):
    if len(out) >= MAX_NODES or depth > MAX_DEPTH:
        return
    try:
        role = node.get_role_name() or ""
        name = node.get_name() or ""
        rect = None
        try:
            r = node.get_extents(Atspi.CoordType.SCREEN)
            rect = {"x": int(r.x), "y": int(r.y), "w": int(r.width), "h": int(r.height)}
        except Exception:
            pass
        idx = len(out)
        out.append({"element_index": idx, "role": role, "name": name[:200],
                    "rect": rect, "depth": depth})
        lines.append(f"[{idx}] {role} {name[:120]}")
        count = min(node.get_child_count(), MAX_NODES - len(out))
        for i in range(max(0, count)):
            child = node.get_child_at_index(i)
            if child is not None:
                _walk(Atspi, child, depth + 1, out, lines)
    except Exception:
        return


def tree(args=None):
    args = args or {}
    offset = max(0, int(args.get("offset", 0)))
    Atspi = _atspi()
    elements, lines = [], []
    for i in range(max(1, Atspi.get_desktop_count())):
        desktop = Atspi.get_desktop(i)
        for j in range(min(desktop.get_child_count(), 40)):
            app = desktop.get_child_at_index(j)
            if app is not None:
                _walk(Atspi, app, 0, elements, lines)
            if len(elements) >= MAX_NODES:
                break
        if len(elements) >= MAX_NODES:
            break
    text = ("\n".join(lines) + "\n").encode(errors="replace")
    clip = text[offset:offset + CLIP_BYTES].decode(errors="replace")
    sid = hashlib.sha256((str(time.time_ns()) + clip[:80]).encode()).hexdigest()[:16]
    _SNAPSHOTS[sid] = {"elements": elements, "ts": time.time()}
    for old in list(_SNAPSHOTS)[:-8]:
        _SNAPSHOTS.pop(old, None)
    return scrub({"ok": True, "snapshot_id": sid, "backend": "Atspi-2.0",
                  "element_count": len(elements), "text": clip,
                  "text_bytes": len(text), "offset": offset,
                  "clipped": len(text) > offset + CLIP_BYTES,
                  "elements": elements})


def element(snapshot_id, index):
    snap = _SNAPSHOTS.get(snapshot_id)
    if not snap:
        return None
    try:
        return snap["elements"][int(index)]
    except (IndexError, ValueError, TypeError):
        return None


def doctor():
    try:
        Atspi = _atspi()
        count = Atspi.get_desktop_count()
        return {"ready": count > 0, "backend": "Atspi-2.0",
                "desktops": count,
                "typelib": any(Path(p).is_file() for p in (
                    "/usr/lib/x86_64-linux-gnu/girepository-1.0/Atspi-2.0.typelib",
                    "/usr/lib64/girepository-1.0/Atspi-2.0.typelib"))}
    except Exception as exc:
        return {"ready": False, "backend": "Atspi-2.0", "error": type(exc).__name__}
