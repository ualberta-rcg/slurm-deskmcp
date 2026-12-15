#!/usr/bin/env python3
"""Allowlisted application catalog: list, launch and observe state.

Fixed argv only, no shell, no arbitrary command strings. PID ownership is
tracked in-process and mirrored to $RUN_ROOT/apps.json (0600). The `apps`
capability group is OFF by default and enabled explicitly for trusted runs
(DESKMCP_CAPABILITIES=core,xtest,cdp,images,a11y,apps).

    app.list {}                        -> catalog + availability
    app.launch {"name": "xterm"}       -> pid, argv (scrubbed), log path
    app.state {"pid": 1234}            -> alive + EWMH windows
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import re

from client import scrub

MAX_LAUNCH = 16
_PIDS: dict[int, dict] = {}
# Apps launched through MCP get a narrow environment, never the job's whole
# one: TYK_KEY/bearer tokens are for provider adapters only (config/redaction.yml).
SAFE_ENV_KEYS = frozenset({
    "DISPLAY", "PATH", "HOME", "TMP", "XAUTHORITY", "LANG", "LC_ALL",
    "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
    "MPLCONFIGDIR", "no_proxy", "NO_PROXY", "http_proxy", "https_proxy",
    "HTTP_PROXY", "HTTPS_PROXY", "SLURM_JOB_ID", "RUN_ROOT",
    # CVMFS module-loaded apps (gnuplot, ffmpeg) need their library path.
    "LD_LIBRARY_PATH",
})
SECRET_ENV_RE = re.compile(r"(?i)(key|token|secret|passwd|password|credential)")


def _child_env():
    return {k: v for k, v in os.environ.items()
            if k in SAFE_ENV_KEYS and not SECRET_ENV_RE.search(k)}

# name -> (binary, fixed argv tail, requires_display)
CATALOG = {
    "xterm": ("xterm", ["-geometry", "100x30+40+40", "-fa", "Monospace", "-fs", "12"], True),
    "xfce4-terminal": ("xfce4-terminal", ["--disable-server"], True),
    "chrome": ("google-chrome-stable", ["--no-sandbox", "--disable-gpu",
               "--password-store=basic", "--use-mock-keychain",
               "--no-first-run", "--no-default-browser-check",
               "--new-window", "about:blank"], True),
    "gnuplot": ("gnuplot", ["-e", "set terminal png; set output 'gnuplot_check.png'; plot sin(x)"], False),
    "import": ("import", ["-window", "root"], True),
    "ffmpeg": ("ffmpeg", ["-version"], False),
}
HEAVY = {"qgis": ("qgis", [], True), "paraview": ("paraview", [], True)}


def available(name):
    entry = CATALOG.get(name) or (HEAVY.get(name) if
                                  os.environ.get("DESKMCP_ENABLE_HEAVY_APPS") == "1" else None)
    if not entry:
        return None
    return entry if shutil.which(entry[0]) else None


def list_apps(args=None):
    names = sorted(CATALOG) + (sorted(HEAVY) if
                               os.environ.get("DESKMCP_ENABLE_HEAVY_APPS") == "1" else [])
    return {"ok": True, "apps": [{"name": n, "binary": (CATALOG.get(n) or HEAVY[n])[0],
                                  "available": available(n) is not None,
                                  "fixed_argv": True, "requires_display":
                                  (CATALOG.get(n) or HEAVY[n])[2]} for n in names],
            "heavy_enabled": os.environ.get("DESKMCP_ENABLE_HEAVY_APPS") == "1",
            "launched": len(_PIDS)}


def launch(args):
    name = str(args.get("name", ""))
    entry = available(name)
    if not entry:
        return {"ok": False, "error": "APP_NOT_ALLOWLISTED_OR_MISSING", "name": name}
    if len(_PIDS) >= MAX_LAUNCH:
        return {"ok": False, "error": "launch cap reached"}
    root = Path(os.environ.get("RUN_ROOT", "."))
    logs = root / "app_logs"
    logs.mkdir(parents=True, exist_ok=True)
    binary, tail, _ = entry
    # Optional fixed extra args come only from a small allowlist, never a shell.
    if name == "import":
        out = root / "images" / f"app_{int(time.time() * 1000)}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        tail = ["-display", os.environ.get("DISPLAY", ""), "-window", "root", str(out)]
    argv = [binary] + tail[:16]
    log = logs / f"{name}_{int(time.time() * 1000)}.log"
    fh = open(log, "w")  # noqa: SIM115 - child owns the descriptor after Popen
    try:
        p = subprocess.Popen(argv, stdout=fh, stderr=subprocess.STDOUT,
                             cwd=str(root), env=_child_env(), start_new_session=True)
    except OSError as exc:
        fh.close()
        return {"ok": False, "error": type(exc).__name__}
    _PIDS[p.pid] = {"pid": p.pid, "name": name, "argv": argv,
                    "log": str(log), "ts": time.time()}
    _write_state(root)
    return {"ok": True, "pid": p.pid, "name": name, "argv": scrub(argv),
            "log": str(log)}


def _alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError):
        return False


def state(args):
    root = Path(os.environ.get("RUN_ROOT", "."))
    pid = args.get("pid")
    if pid is None:
        entries = [{"pid": k, "name": v["name"], "alive": _alive(k)}
                   for k, v in _PIDS.items()]
    else:
        v = _PIDS.get(int(pid), {})
        entries = [{"pid": int(pid), "name": v.get("name", "unknown"),
                    "alive": _alive(pid), "log": v.get("log", "")}]
    try:
        import x11
        windows = x11.windows().get("windows", [])
    except Exception:
        windows = []
    return {"ok": True, "processes": entries, "windows": windows,
            "state_file": str(root / "apps.json")}


def _write_state(root):
    p = root / "apps.json"
    p.write_text(json.dumps({"launched": list(_PIDS.values())}, indent=2,
                            sort_keys=True) + "\n")
    os.chmod(p, 0o600)


def doctor():
    return {"ready": True, "allowlist": sorted(CATALOG),
            "available": [n for n in CATALOG if available(n)],
            "launch_cap": MAX_LAUNCH, "shell": False}
