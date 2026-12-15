#!/usr/bin/env python3
"""Screen images with coordinates, scaling, SoM and image content blocks.

Adapted from claude-quickstarts (XGA/WXGA scaling in tools), OpenAgentFleet
(WebP frame + SoM badges) and OSWorld (observation_type ablation). No PIL on the
compute image: `import`/`convert`/`identify` and ffmpeg are invoked with fixed
argv only. Files are 0600 under $RUN_ROOT/images; events hash them.

    image.capture {"source": "screen"}       -> path, bytes, sha256, geometry
    image.scale {"path": "...", "preset": "xga"}  -> scaled path + coord mapping
    image.content {"path": "...", "som": false}   -> bounded base64 content block
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

from client import scrub
import x11

PRESETS = {"xga": (1024, 768), "wxga": (1280, 800), "native": (0, 0)}
MAX_CONTENT_BYTES = 700 * 1024
MAX_SOM_RECTS = 30


def out_dir():
    d = Path(os.environ.get("RUN_ROOT", ".")) / "images"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _argv(argv, timeout=25):
    try:
        p = subprocess.run(argv, capture_output=True, text=True,
                           timeout=timeout, check=False)
        return {"returncode": p.returncode, "stdout": scrub(p.stdout[:4000]),
                "stderr": scrub(p.stderr[:2000])}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"returncode": -1, "stdout": "", "stderr": type(exc).__name__}


def _file(p, source, geometry=None):
    p = Path(p)
    data = p.read_bytes()
    os.chmod(p, 0o600)
    dim = _argv(["identify", "-format", "%w %h", str(p)])
    w, h = (0, 0)
    if dim["returncode"] == 0:
        nums = re.findall(r"\d+", dim["stdout"])
        if len(nums) >= 2:
            w, h = int(nums[0]), int(nums[1])
    return {"ok": bool(data), "path": str(p), "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "width": w, "height": h,
            "source": source, "geometry": geometry or x11.doctor().get("geometry", {})}


def capture(args=None):
    args = args or {}
    source = str(args.get("source", "screen"))
    if source == "browser":
        import browser
        r = browser.screenshot(args)
        return {**r, "source": "browser"} if r.get("ok") else r
    if source not in ("screen", "root"):
        return {"ok": False, "error": "source must be screen or browser"}
    p = out_dir() / f"screen_{int(time.time() * 1000)}.png"
    disp = os.environ.get("DISPLAY", "")
    res = _argv(["import", "-display", disp, "-window", "root", str(p)])
    if res["returncode"] != 0 or not p.is_file():
        return {"ok": False, "error": "import failed", "detail": res}
    return _file(p, "screen")


def scale(args):
    p = Path(str(args.get("path", "")))
    if not p.is_file() or p.suffix.lower() != ".png":
        return {"ok": False, "error": "a captured PNG path is required"}
    # Only images produced by this run may be read back.
    root = Path(os.environ.get("RUN_ROOT", ".")).resolve()
    if root not in p.resolve().parents:
        return {"ok": False, "error": "path outside this run root"}
    preset = str(args.get("preset", "xga"))
    if preset not in PRESETS:
        return {"ok": False, "error": "preset must be xga, wxga or native"}
    dim = _argv(["identify", "-format", "%w %h", str(p)])
    nums = re.findall(r"\d+", dim.get("stdout", ""))
    if len(nums) < 2:
        return {"ok": False, "error": "identify failed"}
    ow, oh = int(nums[0]), int(nums[1])
    tw, th = PRESETS[preset] if preset != "native" else (ow, oh)
    out = out_dir() / f"{p.stem}_{preset}.png"
    res = _argv(["convert", str(p), "-resize", f"{tw}x{th}!", str(out)])
    if res["returncode"] != 0 or not out.is_file():
        return {"ok": False, "error": "convert failed", "detail": res}
    info = _file(out, f"scale:{preset}")
    sx, sy = ow / max(tw, 1), oh / max(th, 1)
    return {**info, "original": {"width": ow, "height": oh},
            "scaled": {"width": tw, "height": th},
            "coordinate_scale": {"x": round(sx, 6), "y": round(sy, 6)},
            "map_to_original": "x_orig = x_scaled * coordinate_scale.x; same for y"}


def som(args):
    """Set-of-Marks badge overlay from DOM/a11y rects (per-provider flag)."""
    if os.environ.get("DESKMCP_SOM", "0") != "1":
        return {"ok": False, "error": "SOM_DISABLED",
                "hint": "DESKMCP_SOM=1 for providers that benefit from SoM"}
    p = Path(str(args.get("path", "")))
    root = Path(os.environ.get("RUN_ROOT", ".")).resolve()
    if not p.is_file() or root not in p.resolve().parents:
        return {"ok": False, "error": "a captured PNG inside this run root is required"}
    rects = args.get("rects", [])
    if not isinstance(rects, list):
        return {"ok": False, "error": "rects must be a list"}
    out = out_dir() / f"{p.stem}_som.png"
    cmd = ["convert", str(p), "-fill", "red", "-stroke", "white"]
    used = 0
    for i, r in enumerate(rects[:MAX_SOM_RECTS]):
        if not isinstance(r, dict) or "x" not in r or "y" not in r:
            continue
        x, y = int(r["x"]), int(r["y"])
        w, h = max(8, int(r.get("w", 40))), max(8, int(r.get("h", 20)))
        cmd += ["-draw", f"rectangle {x},{y} {x+w},{y+h}",
                "-draw", f"text {x+2},{y+14} '{i}'"]
        used += 1
    cmd.append(str(out))
    res = _argv(cmd)
    if res["returncode"] != 0 or not out.is_file():
        return {"ok": False, "error": "SoM overlay failed", "detail": res}
    return {**_file(out, "som"), "marks": used}


def content(args):
    """Bounded image content block; screen content never goes off-cluster."""
    p = Path(str(args.get("path", "")))
    root = Path(os.environ.get("RUN_ROOT", ".")).resolve()
    if not p.is_file() or root not in p.resolve().parents:
        return {"ok": False, "error": "a captured PNG inside this run root is required"}
    if os.environ.get("DESKMCP_EXTERNAL_CALLS", "0") == "1":
        return {"ok": False, "error": "EXTERNAL_SCREEN_CONTENT_FORBIDDEN",
                "hint": "config/redaction.yml frames_to_external_provider: false"}
    raw = p.read_bytes()
    if len(raw) > MAX_CONTENT_BYTES:
        scaled = scale({"path": str(p), "preset": "wxga"})
        if not scaled.get("ok"):
            return scaled
        p = Path(scaled["path"])
        raw = p.read_bytes()
    return {"ok": True, "type": "image", "media_type": "image/png",
            "path": str(p), "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "base64": base64.b64encode(raw).decode(),
            "external_provider": False}


def doctor():
    import shutil
    return {"ready": all(shutil.which(b) for b in ("import", "convert", "identify")),
            "backends": {b: bool(shutil.which(b)) for b in
                         ("import", "convert", "identify", "ffmpeg")},
            "som_enabled": os.environ.get("DESKMCP_SOM", "0") == "1",
            "presets": sorted(PRESETS)}
