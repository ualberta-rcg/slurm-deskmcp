#!/usr/bin/env python3
"""Approval gate before a tools/call is dispatched (config/permissions.yml).

Minimal reader for the specific flat-list YAML this project uses; no PyYAML
dependency and no permissive defaults. Mirrors the same checks in
mcp/server.py and agent/loop.py so a misconfigured client cannot bypass them.

    python3 -I agent/approvals.py --self-test
"""
from __future__ import annotations

import argparse
import fnmatch
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
CONFIG = PROJECT / "config" / "permissions.yml"

# Hard-coded backstop: these must stay denied even if the config is edited.
ALWAYS_DENIED = frozenset({"run_shell", "desktop.shell", "slurm.cancel_job"})
EXACT_ALLOW = frozenset({"alliance_docs_query"})


def _flat_list(text, key):
    """Return the `- item` lines under a `key:` heading at any indent."""
    out, active = [], False
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith(key + ":"):
            active = True
            continue
        if active:
            if s.startswith("- "):
                out.append(s[2:].strip().strip('"').strip("'").split(" #")[0].strip())
            elif not s.startswith(" ") and ":" in s:
                active = False
    return out


def config_lists():
    text = CONFIG.read_text() if CONFIG.is_file() else ""
    return {"deny_tool_names": _flat_list(text, "tool_names"),
            "deny_paths": _flat_list(text, "paths"),
            "deny_commands": _flat_list(text, "commands"),
            "ask_actions": _flat_list(text, "actions")}


def _namespaces():
    text = (PROJECT / "config" / "guardrails.yml").read_text()
    return _flat_list(text, "tool_allowlist_namespaces")


def tool_allowed(name):
    if name in ALWAYS_DENIED:
        return False
    if name in EXACT_ALLOW:
        return True
    for ns in _namespaces():
        ns = ns.split(" #")[0].strip()
        if ns.endswith(".*") and name.startswith(ns[:-1]):
            return True
        if fnmatch.fnmatch(name, ns):
            return True
    return False


def path_denied(path):
    p = str(path)
    denied = config_lists()["deny_paths"]
    return any(p.startswith(d.replace("~", str(Path.home()))) or
               fnmatch.fnmatch(p, d.replace("~", str(Path.home())))
               for d in denied)


def approve(action, *, human_approved=False):
    """Return 'allow' | 'ask' | 'deny'. v1 has no interactive approver, so a
    confirm_before action is never auto-approved ('ask' -> caller declines)."""
    lists = config_lists()
    if action in ("delete_data", "display_or_modify_credentials",
                  "enter_unrelated_directories", "expose_sensitive_data_to_external_provider"):
        return "deny"
    if action in lists["ask_actions"] or action in _flat_list(
            (PROJECT / "config" / "guardrails.yml").read_text(), "confirm_before"):
        return "allow" if human_approved else "ask"
    return "allow"


def self_test():
    assert not tool_allowed("run_shell")
    assert not tool_allowed("slurm.cancel_job")
    assert tool_allowed("browser.fixture_get")
    assert tool_allowed("desktop.click")
    assert tool_allowed("router.select")
    assert tool_allowed("image.capture")      # v2 namespace, registry-gated
    assert tool_allowed("app.launch")         # off by default in DESKMCP_CAPABILITIES
    assert tool_allowed("alliance_docs_query")
    assert not tool_allowed("random.tool")
    assert approve("file_modification") == "ask"
    assert approve("file_modification", human_approved=True) == "allow"
    assert approve("delete_data") == "deny"
    print("APPROVALS_SELF_TEST=PASS")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--tool", default="")
    ap.add_argument("--action", default="")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.tool:
        print(f"tool={args.tool} allowed={tool_allowed(args.tool)}")
    if args.action:
        print(f"action={args.action} decision={approve(args.action)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
