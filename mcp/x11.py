#!/usr/bin/env python3
"""X11 mouse/keyboard/window control via ctypes XTEST (no xdotool, no shell).

`libX11.so.6` and `libXtst.so.6` are present on the Vulcan compute image; this
module binds them directly so v2's `desktop.*` tools no longer return
TOOL_UNAVAILABLE. Fixed argv only for the EWMH helpers; no shell execution.

All coordinates are absolute X root pixels. `geometry()` gives the coordinate
space; `mcp/images.py` maps scaled image coordinates back into it.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import re
import subprocess
import time

X11 = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
XTST = ctypes.CDLL("libXtst.so.6")

X11.XOpenDisplay.restype = ctypes.c_void_p
X11.XOpenDisplay.argtypes = [ctypes.c_char_p]
X11.XCloseDisplay.argtypes = [ctypes.c_void_p]
X11.XDefaultRootWindow.restype = ctypes.c_ulong
X11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
X11.XDisplayWidth.restype = ctypes.c_int
X11.XDisplayWidth.argtypes = [ctypes.c_void_p, ctypes.c_int]
X11.XDisplayHeight.restype = ctypes.c_int
X11.XDisplayHeight.argtypes = [ctypes.c_void_p, ctypes.c_int]
X11.XDefaultScreen.argtypes = [ctypes.c_void_p]
X11.XStringToKeysym.restype = ctypes.c_ulong
X11.XStringToKeysym.argtypes = [ctypes.c_char_p]
X11.XKeysymToKeycode.restype = ctypes.c_ubyte
X11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
X11.XFlush.argtypes = [ctypes.c_void_p]
X11.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
XTST.XTestFakeMotionEvent.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_int, ctypes.c_ulong]
XTST.XTestFakeButtonEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                      ctypes.c_int, ctypes.c_ulong]
XTST.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                   ctypes.c_int, ctypes.c_ulong]
X11.XGetGeometry.restype = ctypes.c_int
X11.XGetGeometry.argtypes = [ctypes.c_void_p, ctypes.c_ulong,
                             ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int),
                             ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_uint),
                             ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint),
                             ctypes.POINTER(ctypes.c_uint)]
X11.XTranslateCoordinates.restype = ctypes.c_int
X11.XTranslateCoordinates.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
                                      ctypes.c_int, ctypes.c_int,
                                      ctypes.POINTER(ctypes.c_int),
                                      ctypes.POINTER(ctypes.c_int),
                                      ctypes.POINTER(ctypes.c_ulong)]
X11.XRaiseWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
X11.XSetInputFocus.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
# Xlib's default handler exits the process on BadWindow/BadMatch. A control
# sidecar must survive a stale window id instead of taking the MCP server down.
X11.XSetErrorHandler.restype = ctypes.c_int
X11.XSetErrorHandler.argtypes = [ctypes.c_void_p]
_IGNORE_X_ERROR = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(
    lambda _display, _event: 0)
X11.XSetErrorHandler(ctypes.cast(_IGNORE_X_ERROR, ctypes.c_void_p))
WID_RE = re.compile(r"^0x[0-9a-fA-F]+$")

SPECIAL = {" ": "space", "\n": "Return", "\t": "Tab", "!": "exclam",
           '"': "quotedbl", "#": "numbersign", "$": "dollar", "%": "percent",
           "&": "ampersand", "'": "apostrophe", "(": "parenleft",
           ")": "parenright", "*": "asterisk", "+": "plus", ",": "comma",
           "-": "minus", ".": "period", "/": "slash", ":": "colon",
           ";": "semicolon", "<": "less", "=": "equal", ">": "greater",
           "?": "question", "@": "at", "[": "bracketleft", "\\": "backslash",
           "]": "bracketright", "^": "asciicircum", "_": "underscore",
           "`": "grave", "{": "braceleft", "|": "bar", "}": "braceright",
           "~": "asciitilde"}
MODIFIERS = {"ctrl": "Control_L", "control": "Control_L", "alt": "Alt_L",
             "shift": "Shift_L", "super": "Super_L", "meta": "Super_L"}
MAX_TEXT = 500
MAX_ACTIONS = 32


class XError(RuntimeError):
    pass


class Display:
    def __init__(self):
        name = os.environ.get("DISPLAY", "")
        if not re.fullmatch(r":[0-9]+", name):
            raise XError("invalid DISPLAY")
        self.ptr = X11.XOpenDisplay(name.encode())
        if not self.ptr:
            raise XError("XOpenDisplay failed")
        self.screen = X11.XDefaultScreen(self.ptr)

    def close(self):
        if self.ptr:
            X11.XCloseDisplay(self.ptr)
            self.ptr = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def geometry(self):
        return {"width": X11.XDisplayWidth(self.ptr, self.screen),
                "height": X11.XDisplayHeight(self.ptr, self.screen),
                "root": int(X11.XDefaultRootWindow(self.ptr)),
                "display": os.environ.get("DISPLAY", "")}

    def flush(self):
        X11.XFlush(self.ptr)
        X11.XSync(self.ptr, 0)

    def window_geometry(self, wid):
        """Absolute root coordinates of a top-level window, for window-relative clicks."""
        root = ctypes.c_ulong()
        x, y = ctypes.c_int(), ctypes.c_int()
        w, h, border, depth = (ctypes.c_uint() for _ in range(4))
        if not X11.XGetGeometry(self.ptr, ctypes.c_ulong(wid), ctypes.byref(root),
                                ctypes.byref(x), ctypes.byref(y), ctypes.byref(w),
                                ctypes.byref(h), ctypes.byref(border), ctypes.byref(depth)):
            raise XError("XGetGeometry failed")
        ax, ay, child = ctypes.c_int(), ctypes.c_int(), ctypes.c_ulong()
        if X11.XTranslateCoordinates(self.ptr, ctypes.c_ulong(wid),
                                     ctypes.c_ulong(int(X11.XDefaultRootWindow(self.ptr))),
                                     0, 0, ctypes.byref(ax), ctypes.byref(ay),
                                     ctypes.byref(child)):
            x, y = ax, ay
        return {"x": int(x.value), "y": int(y.value),
                "w": int(w.value), "h": int(h.value)}

    def keycode(self, name):
        sym = X11.XStringToKeysym(name.encode())
        if not sym:
            raise XError(f"unknown keysym {name}")
        code = X11.XKeysymToKeycode(self.ptr, sym)
        if not code:
            raise XError(f"no keycode for {name}")
        return int(code)

    def key_event(self, name, press):
        if not XTST.XTestFakeKeyEvent(self.ptr, self.keycode(name), 1 if press else 0, 0):
            raise XError("XTestFakeKeyEvent failed")

    def move(self, x, y):
        w, h = self.geometry()["width"], self.geometry()["height"]
        if not (0 <= x < w and 0 <= y < h):
            raise XError(f"({x},{y}) outside {w}x{h}")
        if not XTST.XTestFakeMotionEvent(self.ptr, self.screen, int(x), int(y), 0):
            raise XError("XTestFakeMotionEvent failed")
        self.flush()

    def button(self, button, press):
        if button not in (1, 2, 3, 4, 5):
            raise XError("button must be 1..5")
        if not XTST.XTestFakeButtonEvent(self.ptr, button, 1 if press else 0, 0):
            raise XError("XTestFakeButtonEvent failed")
        self.flush()

    def click(self, x, y, button=1):
        self.move(x, y)
        self.button(button, True)
        self.button(button, False)

    def drag(self, x1, y1, x2, y2):
        self.move(x1, y1)
        self.button(1, True)
        self.move(x2, y2)
        self.button(1, False)

    def scroll(self, amount):
        button = 5 if amount > 0 else 4
        for _ in range(min(abs(int(amount)), 20)):
            self.button(button, True)
            self.button(button, False)

    def chord(self, spec):
        parts = [p.strip() for p in str(spec).split("+") if p.strip()]
        if not parts or len(parts) > 5:
            raise XError("invalid chord")
        mods = [MODIFIERS.get(p.lower(), "") for p in parts[:-1]]
        if not all(mods):
            raise XError("unknown modifier")
        main = parts[-1]
        if len(main) == 1 and main.isprintable():
            name = SPECIAL.get(main, main)
            shifted = main.isupper() or main in '~!@#$%^&*()_+{}|:"<>?'
            if shifted:
                name = SPECIAL.get(main.lower(), main.lower())
                if main.isupper():
                    name = main.lower()
                mods.append("Shift_L")
        else:
            name = main[:40]
            shifted = False
        held = []
        try:
            for m in mods:
                self.key_event(m, True)
                held.append(m)
            self.key_event(name, True)
            self.key_event(name, False)
        finally:
            for m in reversed(held):
                self.key_event(m, False)
        self.flush()

    def type_text(self, text):
        text = str(text)[:MAX_TEXT]
        for ch in text:
            if ch == "\n":
                self.chord("Return")
                continue
            shifted = ch.isupper() or ch in '~!@#$%^&*()_+{}|:"<>?'
            name = SPECIAL.get(ch, ch) if not shifted else \
                SPECIAL.get(ch, ch.lower() if ch.isupper() else ch)
            if shifted and ch.isupper():
                name = ch.lower()
            try:
                if shifted:
                    self.key_event("Shift_L", True)
                self.key_event(name, True)
                self.key_event(name, False)
            finally:
                if shifted:
                    self.key_event("Shift_L", False)
        self.flush()


def geometry():
    with Display() as d:
        return d.geometry()


def action(kind, args):
    """One bounded action; returns a small observation dict."""
    with Display() as d:
        if kind == "move":
            d.move(int(args.get("x", 0)), int(args.get("y", 0)))
            out = {"moved": [int(args.get("x", 0)), int(args.get("y", 0))]}
        elif kind == "click":
            d.click(int(args.get("x", 0)), int(args.get("y", 0)),
                    int(args.get("button", 1)))
            out = {"clicked": [int(args.get("x", 0)), int(args.get("y", 0))]}
        elif kind == "drag":
            d.drag(*(int(args.get(k, 0)) for k in ("x1", "y1", "x2", "y2")))
            out = {"dragged": True}
        elif kind == "scroll":
            d.scroll(int(args.get("amount", 1)))
            out = {"scrolled": int(args.get("amount", 1))}
        elif kind == "type":
            text = str(args.get("text", ""))[:MAX_TEXT]
            d.type_text(text)
            out = {"typed_chars": len(text)}
        elif kind == "key":
            d.chord(str(args.get("key", "")))
            out = {"key": str(args.get("key", ""))[:60]}
        else:
            raise XError(f"unknown action {kind}")
    return {"ok": True, "geometry": geometry(), **out}


def batch(actions):
    if not isinstance(actions, list) or len(actions) > MAX_ACTIONS:
        raise XError(f"batch must be a list of <= {MAX_ACTIONS} actions")
    results = []
    for a in actions:
        results.append(action(str(a.get("kind", "")), a))
        time.sleep(0.01)                 # bounded UI pacing, not a poll loop
    return {"ok": True, "actions": len(results), "results": results}


def activate(args):
    """Raise + focus an EWMH window; its geometry comes back for safe clicks."""
    wid = str(args.get("id", ""))
    if not WID_RE.fullmatch(wid):
        raise XError("window id must be 0x...")
    with Display() as d:
        win = ctypes.c_ulong(int(wid, 16))
        X11.XRaiseWindow(d.ptr, win)
        X11.XSetInputFocus(d.ptr, win, 2, 0)   # RevertToParent, CurrentTime
        d.flush()
        return {"ok": True, "activated": wid,
                "geometry": d.window_geometry(int(wid, 16)),
                "display_geometry": d.geometry()}


def windows():
    """EWMH window list, titles and absolute geometry via fixed xprop argv."""
    disp = os.environ.get("DISPLAY", "")
    p = subprocess.run(["xprop", "-display", disp, "-root", "_NET_CLIENT_LIST"],
                       capture_output=True, text=True, timeout=10, check=False)
    ids = re.findall(r"0x[0-9a-fA-F]+", p.stdout)
    out = []
    with Display() as d:
        for wid in ids[:40]:
            q = subprocess.run(["xprop", "-display", disp, "-id", wid,
                                "_NET_WM_NAME", "WM_NAME", "_NET_WM_WINDOW_TYPE"],
                               capture_output=True, text=True, timeout=5, check=False)
            titles = re.findall(r'= "?(.*?)"?\n', q.stdout)
            try:
                geo = d.window_geometry(int(wid, 16))
            except (XError, ValueError):
                geo = {}
            out.append({"id": wid, "titles": [t[:200] for t in titles],
                        "geometry": geo})
        return {"ok": True, "windows": out, "geometry": d.geometry(),
                "ewmh_available": bool(ids)}


def doctor():
    """Readiness report for capabilities.json (no shell, no credentials)."""
    try:
        with Display() as d:
            g = d.geometry()
        return {"ready": True, "backend": "ctypes XTEST", "geometry": g,
                "xtest_library": "libXtst.so.6"}
    except (OSError, XError) as exc:
        return {"ready": False, "backend": "ctypes XTEST", "error": type(exc).__name__}
