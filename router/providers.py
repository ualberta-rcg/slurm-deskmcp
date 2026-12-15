#!/usr/bin/env python3
"""Runtime provider config: conf + env precedence, credential-safe by design.

`api_key_env` / `base_url_env` are ENV NAMES, never values. `redacted_view()`
is what MCP `router.*` tools may expose; `key()` returns a value only to the
adapter that builds a child request. No key on argv, no env/header dumps, no
key-shaped strings in logs.

    python3 -I -B router/providers.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = PROJECT / "config" / "providers.json"
KINDS = frozenset({"openai_compat", "anthropic_compat"})
ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
ROLES = ("planning", "summarize", "perception", "science", "control")


class ConfigError(ValueError):
    pass


def _env_id(pid):
    return re.sub(r"[^A-Z0-9_]", "_", str(pid).upper())


def _load_raw(path=None):
    p = Path(path or os.environ.get("DESKMCP_PROVIDERS", str(DEFAULT_CONFIG)))
    doc = json.loads(p.read_text())
    if not isinstance(doc, dict) or not isinstance(doc.get("providers"), list):
        raise ConfigError("providers.json must have a providers list")
    return doc


def _validate(entry):
    if not isinstance(entry, dict):
        raise ConfigError("provider entry must be an object")
    pid = str(entry.get("id", ""))
    if not re.fullmatch(r"[a-z0-9_]+", pid):
        raise ConfigError("provider id must be lowercase alphanumeric")
    if entry.get("kind") not in KINDS:
        raise ConfigError(f"unknown provider kind for {pid}")
    for field in ("api_key_env", "base_url_env", "key_env"):
        name = entry.get(field)
        if name and not ENV_NAME_RE.fullmatch(str(name)):
            raise ConfigError(f"{field} must be an env NAME, never a value")
    if not entry.get("api_key_env"):
        raise ConfigError(f"{pid} needs api_key_env (NAME only)")
    base = str(entry.get("base_url") or "")
    if base and not base.startswith("https://"):
        raise ConfigError(f"{pid} base_url must be https or empty (resolved from env)")
    return pid


def _probe_doc():
    """The in-job status-only probe's verdict, or None. Never contains a key."""
    root = os.environ.get("RUN_ROOT", "")
    if not root:
        return None
    p = Path(root) / "provider_reach.json"
    if not p.is_file():
        return None
    try:
        doc = json.loads(p.read_text())
    except (ValueError, OSError):
        return None
    return doc if isinstance(doc, dict) else None


def _apply_env(entry):
    """Env wins over conf; no credential values are read here, only names/URLs."""
    out = dict(entry)
    pid = _env_id(out["id"])
    mapping = {
        "base_url": f"DESKMCP_PROVIDER_{pid}_BASE_URL",
        "chat_path": f"DESKMCP_PROVIDER_{pid}_CHAT_PATH",
        "api_key_env": f"DESKMCP_PROVIDER_{pid}_KEY_ENV",
    }
    for field, var in mapping.items():
        if os.environ.get(var):
            out[field] = os.environ[var]
    if not ENV_NAME_RE.fullmatch(str(out["api_key_env"])):
        raise ConfigError("DESKMCP_PROVIDER_<ID>_KEY_ENV must be an env NAME")
    if not out.get("base_url") and out.get("base_url_env"):
        # Host-only value from the job's own environment (provider_probe sets it
        # after a redaction filter). Never printed by this module.
        host = os.environ.get(out["base_url_env"], "")
        if host.startswith("https://"):
            out["base_url"] = host.rstrip("/")
    if os.environ.get("DESKMCP_EXTERNAL_CALLS", "") == "1":
        out["external_calls_allowed"] = True
    if os.environ.get("DESKMCP_ALWAYS_UP_ONLY") == "1":
        out["always_up_only"] = True
    # An env flag alone cannot claim egress: the in-job probe must have written
    # a matching, status-only verdict for THIS base URL. Shape is probe-decided.
    if os.environ.get(f"DESKMCP_PROVIDER_{pid}_EGRESS_VERIFIED") == "1":
        probe = _probe_doc()
        if (probe and probe.get("status") == "reachable" and
                probe.get("host") == str(out.get("base_url", "")).rstrip("/") and
                probe.get("shape") in KINDS):
            out["egress_verified"] = True
            out["shape_verified"] = True
            out["kind"] = probe["shape"]
            out["chat_path"] = probe.get("chat_path", out.get("chat_path"))
    return out


def external_calls(doc=None):
    if os.environ.get("DESKMCP_EXTERNAL_CALLS", "") == "1":
        return True
    doc = doc or {}
    return bool((doc.get("defaults") or {}).get("external_calls", False))


def load(path=None):
    """Return (providers list, defaults). External providers are gated here."""
    doc = _load_raw(path)
    out = []
    for raw in doc["providers"]:
        pid = _validate(raw)
        entry = _apply_env(raw)
        usable = bool(entry.get("enabled")) and bool(entry.get("base_url"))
        if entry.get("external"):
            usable = usable and external_calls(doc) and bool(entry.get("egress_verified"))
        if entry.get("always_up_only") is False and os.environ.get("DESKMCP_ALWAYS_UP_ONLY") == "1":
            usable = False
        entry["usable"] = usable
        entry["key_present"] = bool(os.environ.get(entry["api_key_env"], ""))
        out.append(entry)
    return out, doc.get("defaults", {})


def key(entry):
    """Credential VALUE for one adapter request only; never log or persist."""
    return os.environ.get(entry["api_key_env"], "")


def redacted_view(entries):
    """Safe for MCP router.* tools and provenance (names + presence only)."""
    return [{"id": e["id"], "kind": e["kind"], "enabled": bool(e.get("enabled")),
             "usable": bool(e.get("usable")), "external": bool(e.get("external")),
             "egress_verified": bool(e.get("egress_verified")),
             "shape_verified": bool(e.get("shape_verified")),
             "cost_class": e.get("cost_class"), "weight": e.get("weight", 0),
             "roles": e.get("roles", []), "always_up_only": e.get("always_up_only"),
             "base_url_configured": bool(e.get("base_url")),
             "api_key_env": e["api_key_env"], "key_present": e.get("key_present", False),
             "chat_path": e.get("chat_path", "")} for e in entries]


def role_models():
    """DESKMCP_ROLE_<ROLE>_MODEL overrides (model names are not secrets)."""
    return {r: os.environ[f"DESKMCP_ROLE_{r.upper()}_MODEL"]
            for r in ROLES if os.environ.get(f"DESKMCP_ROLE_{r.upper()}_MODEL")}


def cost_split(defaults=None):
    """Weights from DESKMCP_COST_SPLIT ('aleph:3,zai:1') or conf defaults."""
    raw = os.environ.get("DESKMCP_COST_SPLIT", "")
    if raw:
        out = {}
        for part in raw.split(","):
            pid, _, weight = part.partition(":")
            try:
                out[pid.strip()] = max(0, int(weight))
            except ValueError:
                raise ConfigError("DESKMCP_COST_SPLIT must be id:weight,...")
        return out
    return dict((defaults or {}).get("cost_split") or {"aleph": 3, "zai": 1})


def self_test():
    doc = _load_raw()
    entries, defaults = load()
    by_id = {e["id"]: e for e in entries}
    assert set(by_id) >= {"aleph", "zai", "openai_compat"}
    assert by_id["aleph"]["kind"] == "openai_compat"
    assert by_id["zai"]["kind"] in KINDS, "shape is probe-decided, not guessed"
    assert by_id["zai"]["api_key_env"] == "ANTHROPIC_AUTH_TOKEN"
    assert not by_id["zai"]["usable"], "external provider must be off by default"
    assert not by_id["openai_compat"]["usable"], "template must stay disabled"
    assert by_id["aleph"]["usable"]
    view = json.dumps(redacted_view(entries))
    assert "ANTHROPIC_AUTH_TOKEN" in view and "TYK_KEY" in view
    assert "key_value" not in view
    for e in entries:
        assert e["api_key_env"] == e["api_key_env"].upper()
    assert cost_split(defaults) == {"aleph": 3, "zai": 1}
    try:
        _validate({"id": "bad", "kind": "openai_compat", "api_key_env": "KEY=secret"})
        raise AssertionError("key-shaped value accepted as an env name")
    except ConfigError:
        pass
    print("PROVIDERS_SELF_TEST=PASS providers=3 external_gated=yes keys=name_only")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--redacted-view", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    entries, defaults = load()
    print(json.dumps({"providers": redacted_view(entries), "cost_split": cost_split(defaults),
                      "role_models": role_models(),
                      "external_calls": external_calls({"defaults": defaults})}, indent=2,
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
