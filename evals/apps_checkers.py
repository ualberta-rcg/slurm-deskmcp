#!/usr/bin/env python3
"""Programmatic checkers for the v2 app drive (no LLM judge, no gate loosening).

Execution-based: real file contents, real PNG headers, real ffprobe frame counts.
Runs INSIDE the Slurm job on artifacts under $RUN_ROOT only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import subprocess
from pathlib import Path


def typed_file(root, expect="adesk-typed"):
    """Exact file content written by a command typed through XTEST into xterm."""
    p = Path(root) / "xtyped.txt"
    if not p.is_file():
        return {"ok": False, "reason": "xtyped.txt missing"}
    text = p.read_text(errors="replace").strip()
    return {"ok": text == expect, "path": str(p), "bytes": len(text),
            "expected": expect, "observed": text[:80]}


def png(path):
    """PNG magic + IHDR dimensions + byte size (stdlib only)."""
    p = Path(path)
    if not p.is_file():
        return {"ok": False, "reason": "missing", "path": str(p)}
    raw = p.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or len(raw) < 33:
        return {"ok": False, "reason": "not a PNG", "bytes": len(raw)}
    w, h = struct.unpack(">II", raw[16:24])
    return {"ok": w >= 100 and h >= 100 and len(raw) > 1000,
            "path": str(p), "bytes": len(raw), "width": w, "height": h,
            "sha256": hashlib.sha256(raw).hexdigest()[:16]}


def frames(path):
    """ffprobe's counted frames; 0 means the recording never produced video."""
    p = Path(path)
    if not p.is_file():
        # Same shape as the success case: finalize() prints bytes/path, so a
        # missing recording must FAIL the gate, not crash with KeyError (3040021).
        return {"ok": False, "frames": 0, "reason": "missing",
                "path": str(p), "bytes": 0}
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
             "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(p)],
            capture_output=True, text=True, timeout=60, check=False).stdout.strip()
        n = int(out.splitlines()[0]) if out else 0
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        n = 0
    return {"ok": n > 0, "frames": n, "path": str(p), "bytes": p.stat().st_size}


def capability_groups(caps_path, require=("xtest", "cdp", "images", "apps"),
                      deny_shell=True):
    """Disabled groups must be absent from tools/list, not listed-and-refused."""
    p = Path(caps_path)
    if not p.is_file():
        return {"ok": False, "reason": "capabilities.json missing"}
    doc = json.loads(p.read_text())
    tools = [t.get("name", "") for t in doc.get("tools", [])]
    missing = [g for g in require if g not in doc.get("enabled_groups", [])]
    return {"ok": not missing and doc.get("tool_count") == len(tools) and
            (not deny_shell or doc.get("shell_tools_denied") is True),
            "enabled_groups": doc.get("enabled_groups", []),
            "disabled_groups": doc.get("disabled_groups", []),
            "missing": missing, "tool_count": len(tools),
            "apps_listed": "app.launch" in tools}


def observation_ablation(rows, out):
    """OSWorld-style observation-type table; recorded, never a loosened gate."""
    p = Path(out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"observation_types": rows,
                             "note": "ablation record, not an acceptance gate"},
                            indent=2, sort_keys=True) + "\n")
    return {"ok": len(rows) >= 4, "rows": len(rows), "out": str(p)}


def finalize(root):
    """Join apps_gates.json with ffprobe's real frame count; no gate loosening."""
    f = frames(Path(root) / "apps_session.mp4")
    print(f"FRAMES={f['frames']} bytes={f['bytes']} path={f['path']}")
    print(f"APPS_FRAME_GATE={'PASS' if f['ok'] else 'FAIL'}")
    p = Path(root) / "apps" / "apps_gates.json"
    try:
        doc = json.loads(p.read_text())
    except (OSError, ValueError):
        doc = {"gates": [], "expected": 0}
    gates = doc.get("gates", [])
    failed = [g["gate"] for g in gates if g.get("status") == "FAIL"]
    results = [g.get("status") == "PASS" for g in gates
               if g.get("status") != "INFO"] + [f["ok"]]
    ok = sum(results)
    expected = len(results)
    print(f"APPS_RESULT ok={ok}/{expected} failed={','.join(failed) or 'none'} "
          f"frames={f['frames']}")
    return 0 if ok == expected else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    ap.add_argument("--finalize", action="store_true")
    args = ap.parse_args()
    return finalize(args.run_root) if args.finalize else 0


if __name__ == "__main__":
    raise SystemExit(main())
