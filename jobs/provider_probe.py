#!/usr/bin/env python3
"""In-job, status-only provider probe for the Z.ai/GLM route.

Reads ~/.claude/settings.json.zai.max INSIDE the Slurm job and extracts only
credential-safe facts: the base URL HOST, model NAMES, env key NAMES, and
whether a token field is present. No token value is printed, written, or logged;
a sentinel self-test verifies the redaction filter. Standard library only.

    python3 -I -B jobs/provider_probe.py --run-root "$RUN_ROOT"
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "mcp"))
from client import scrub  # noqa: E402

SECRET_NAME = re.compile(r"(?i)(token|key|secret|passwd|password|credential)")
SETTINGS = Path(os.environ.get(
    "DESKMCP_ZAI_SETTINGS",
    str(Path(os.environ.get("HOME", ".")) / ".claude" / "settings.json.zai.max")))


def host_only(url):
    """Scheme + host + (optional) safe path prefix; never query/userinfo/token."""
    from urllib.parse import urlparse
    u = urlparse(str(url or ""))
    if u.scheme != "https" or not u.hostname or u.query or u.username:
        return ""
    host = "https://" + u.hostname + (f":{u.port}" if u.port else "")
    path = u.path.rstrip("/")
    if path and not re.fullmatch(r"/[A-Za-z0-9_/-]*", path):
        return ""
    return host, path


def safe_facts(doc):
    env = doc.get("env") or {}
    if not isinstance(env, dict):
        env = {}
    models = {k: str(v)[:80] for k, v in env.items()
              if k.startswith("ANTHROPIC_DEFAULT_") and not SECRET_NAME.search(k)}
    names = sorted(k for k in env if re.fullmatch(r"[A-Z][A-Z0-9_]*", k))
    host, path = host_only(env.get("ANTHROPIC_BASE_URL")) or ("", "")
    return {"base_url_host": host, "base_url_path": path,
            "env_key_names": names,
            "token_field_present": "ANTHROPIC_AUTH_TOKEN" in env,
            "model_names": models,
            "model": str(doc.get("model", ""))[:80],
            "effort_level": str(doc.get("effortLevel", ""))[:40]}


def status_only(url, method="POST"):
    """Status code ONLY: no auth header, no body read, no body logged."""
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, data=b"{}" if method == "POST" else None,
                                 method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return int(r.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)
    except (OSError, ValueError):
        return 0


def reach_verdict(facts):
    """Probe both API shapes; Squid-blocked hosts show up as 000/503/407."""
    host = facts["base_url_host"]
    prefix = facts["base_url_path"]
    if not host:
        return {"status": "unreachable", "shape": "unknown", "host": "",
                "chat_path": "", "codes": {}, "reason": "no_https_base_url"}
    codes = {"anthropic": status_only(host + prefix + "/v1/messages"),
             "openai": status_only(host + prefix + "/v1/chat/completions")}
    a, o = codes["anthropic"], codes["openai"]
    # A real 4xx auth/validation response is a reachable endpoint; 000/503/407
    # through the Squid allowlist is not. No shape is inferred from env names.
    ok_a, ok_o = a not in (0, 503, 407), o not in (0, 503, 407)
    reason = ""
    if ok_a and ok_o and a == o:
        # Both shapes answer identically (e.g. two 401s). Egress works, but
        # status codes alone cannot settle the adapter: fail closed, do not guess.
        shape, chat, reason = "unknown", "", "ambiguous_status_codes"
    elif ok_a and (not ok_o or a not in (404, 405)):
        shape, chat = "anthropic_compat", prefix + "/v1/messages"
    elif ok_o:
        shape, chat = "openai_compat", prefix + "/v1/chat/completions"
    else:
        shape, chat = "unknown", ""
    return {"status": "reachable" if ok_a or ok_o else "unreachable",
            "shape": shape, "host": host, "chat_path": chat, "codes": codes,
            "reason": reason, "public_text_only": True, "credential_sent": False}


def model_from_facts(facts):
    """Probe-decided model NAME from safe facts only; never guessed.

    `ANTHROPIC_DEFAULT_*` names are the credential-safe model facts extracted
    from the settings file; the top-level `model` field is the fallback.
    """
    names = facts.get("model_names") or {}
    for key in ("ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL",
                "ANTHROPIC_DEFAULT_HAIKU_MODEL"):
        if names.get(key):
            return str(names[key])
    return str(facts.get("model") or "")


def redaction_self_test(facts, secret_value):
    """Prove a token-shaped value cannot reach the report or this process's stdout."""
    text = json.dumps(scrub(facts))
    if secret_value and secret_value in text:
        return False
    sentinel = "ADESK_FAKE_TOKEN_7f3c91e0b4a"
    return scrub({"token": sentinel})["token"] == "[REDACTED]"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    args = ap.parse_args()
    root = Path(args.run_root)
    root.mkdir(parents=True, exist_ok=True)
    if not SETTINGS.is_file():
        print("PROVIDER_REACH status=settings_missing shape=unknown host=none")
        return 0
    try:
        doc = json.loads(SETTINGS.read_text())
    except (ValueError, OSError) as exc:
        print(f"PROVIDER_REACH status=parse_error reason={type(exc).__name__}")
        return 1
    facts = safe_facts(doc)
    model = model_from_facts(facts)
    facts["probe_model"] = model  # a NAME from safe facts, never a credential
    # Presence check only: the value is compared, never printed or written.
    secret_value = (doc.get("env") or {}).get("ANTHROPIC_AUTH_TOKEN", "")
    clean = redaction_self_test(facts, str(secret_value))
    facts["redaction_self_test"] = "CLEAN" if clean else "LEAK"
    facts["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    p = root / "provider_probe.json"
    p.write_text(json.dumps(facts, indent=2, sort_keys=True) + "\n")
    os.chmod(p, 0o600)
    if not clean:
        print("PROVIDER_REACH status=redaction_leak shape=unknown")
        return 1
    verdict = reach_verdict(facts)
    q = root / "provider_reach.json"
    q.write_text(json.dumps(verdict, indent=2, sort_keys=True) + "\n")
    os.chmod(q, 0o600)
    print(f"PROVIDER_REACH status={verdict['status']} "
          f"host={facts['base_url_host'] or 'none'} "
          f"anthropic={verdict['codes'].get('anthropic', 0)} "
          f"openai={verdict['codes'].get('openai', 0)} "
          f"shape={verdict['shape']} chat_path={verdict['chat_path'] or 'none'} "
          f"token_present={'yes' if facts['token_field_present'] else 'no'} "
          f"models={len(facts['model_names'])} env_names={len(facts['env_key_names'])} "
          f"redaction_self_test=CLEAN out={q}")
    model_ok = bool(model) and bool(re.fullmatch(r"[A-Za-z0-9._-]{1,80}", model))
    print(f"MODEL_FACT_GATE={'PASS' if model_ok else 'FAIL'} source=safe_facts")
    # Host-only value for child processes; no token on argv or in logs. Never
    # inject the full ANTHROPIC_BASE_URL: its /api/anthropic path is already in
    # the probe-decided chat_path and would be duplicated by the adapter.
    if facts["base_url_host"]:
        lines = [f"export DESKMCP_PROVIDER_ZAI_BASE_URL='{facts['base_url_host']}'"]
        if model_ok:
            lines.append(f"export DESKMCP_PROVIDER_ZAI_MODEL='{model}'")
        (root / "provider_host.env").write_text("\n".join(lines) + "\n")
        os.chmod(root / "provider_host.env", 0o600)
    return 0 if model_ok else 1


if __name__ == "__main__":
    sys.exit(main())
