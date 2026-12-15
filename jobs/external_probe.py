#!/usr/bin/env python3
"""In-job dedicated external probe: one real GLM `/v1/messages` call.

Uses only public, non-sensitive task text and static public tool specs. Reuses
the shared provider-aware router/adapter path (never a duplicate ranker) and
`agent/loop.py:chat()`'s `cost.json` accounting. Captures safe header facts to
verify `anthropic-version` and opt-in `anthropic-beta` forwarding; no credential
value is ever printed or written. Standard library only.

    deskmcp_with_external_keys python3 -I -B jobs/external_probe.py \
        --run-root "$RUN_ROOT" --public-only
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
for d in ("mcp", "router", "agent", "router/adapters"):
    sys.path.insert(0, str(PROJECT / d))
from events import summary  # noqa: E402
from providers import load as load_providers  # noqa: E402
from router import Router, frontier_enabled_from_config  # noqa: E402
from loop import chat, load_catalog  # noqa: E402
from client import SECRET_VALUE_RE  # noqa: E402
from adapters import anthropic_compat  # noqa: E402

PUBLIC_TASK = ("In one short sentence, name one read-only MCP tool namespace "
               "used to inspect a desktop.")
# Static, public MCP-shaped tool specs; no screen/DOM/a11y-derived content.
TOOLS = [
    {"name": "desktop.geometry", "description": "Read the X display geometry.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "slurm.job_status", "description": "Read-only sacct status for a job id.",
     "inputSchema": {"type": "object",
                     "properties": {"job_id": {"type": "string"}},
                     "required": ["job_id"]}},
]
KEY_SHAPED = re.compile(
    r"(?i)(TYK_KEY\s*=\s*\S+|bearer\s+[A-Za-z0-9._\-]{20,}|sk-[A-Za-z0-9._\-]{20,})")
SENTINEL = "ADESK_FAKE_TOKEN_7f3c91e0b4a"


class CaptureRequest:
    """Proxy urllib.request to record SAFE header facts and toolset presence."""

    def __init__(self, real):
        self._real = real
        self.seen = []
        self.tools_sent = False

    def __getattr__(self, name):
        return getattr(self._real, name)

    def Request(self, *args, **kwargs):
        req = self._real.Request(*args, **kwargs)
        self.seen.append(anthropic_compat.normalized_headers(dict(req.header_items())))
        try:
            payload = json.loads(kwargs.get("data") or b"{}")
            self.tools_sent = self.tools_sent or bool(payload.get("tools"))
        except (ValueError, TypeError):
            pass
        return req


class CaptureUrllib:
    def __init__(self, real):
        self.request = CaptureRequest(real.request)


def text_leaks(root):
    hits = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix in (".png", ".mp4") or p.stat().st_size > 2 << 20:
            continue
        text = p.read_text(errors="ignore")
        if SENTINEL in text or KEY_SHAPED.search(text) or SECRET_VALUE_RE.search(text):
            hits.append(str(p.relative_to(root)))
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    ap.add_argument("--beta", default="", help="public anthropic-beta token to forward")
    ap.add_argument("--public-only", action="store_true")
    args = ap.parse_args()
    root = Path(args.run_root)
    if args.public_only:
        assert "base64" not in PUBLIC_TASK and "image_url" not in PUBLIC_TASK
    os.environ["DESKMCP_PROVIDER_ZAI_BETA"] = args.beta
    cap = CaptureUrllib(urllib)
    anthropic_compat.urllib = cap  # confined to this probe process

    problems = []
    norm = anthropic_compat.normalize_tools(TOOLS)
    toolset_ok = len(norm) == len(TOOLS) and all("input_schema" in t for t in norm)
    print(f"TOOLSET_FORWARD normalized={len(norm)} input_schema={'yes' if toolset_ok else 'no'}")
    if not toolset_ok:
        problems.append("toolset_unsupported")

    providers, defaults = load_providers()
    by_id = {p["id"]: p for p in providers}
    zai = by_id.get("zai", {})
    model = os.environ.get("DESKMCP_PROVIDER_ZAI_MODEL", "") or zai.get("model", "")
    usable = bool(zai.get("usable"))
    model_ok = usable and bool(model)
    print(f"EXTERNAL_MODEL_GATE={'PASS' if model_ok else 'FAIL'} usable={usable}")
    if not model_ok:
        problems.append("zai_model_missing")
    r = Router({"models": load_catalog(root)},
               frontier_enabled=frontier_enabled_from_config(),
               providers=providers, defaults=defaults, external_calls=True)
    routes = []
    for x in r.fallback_routes("control", limit=6):
        x = dict(x)
        x["_entry"] = by_id.get(x["provider"])
        routes.append(x)
    # zai-first so the real call reaches GLM instead of an Aleph fallback.
    routes.sort(key=lambda x: 0 if x["provider"] == "zai" else 1)
    print("EXTERNAL_ROUTES=" + ",".join(f"{x['provider']}/{x['model']}" for x in routes))
    if not any(x["provider"] == "zai" for x in routes):
        problems.append("fallback_only")

    messages = [{"role": "system", "content": "Answer briefly and factually."},
                {"role": "user", "content": PUBLIC_TASK}]
    try:
        body, _headers, route = chat(messages, TOOLS, routes, deadline=60,
                                     run_root=str(root))
        print(f"EXTERNAL_CALL provider={route['provider']} model={route['model']} "
              f"endpoint={route['endpoint']} stop_reason={body.get('stop_reason', '')}")
        normalized_ok = bool((body.get("choices") or [{}])[0].get("message"))
        if not normalized_ok:
            problems.append("normalize_failed")
    except RuntimeError:
        print("EXTERNAL_CALL failed=RuntimeError")
        problems.append("call_failed")

    headers = cap.request.seen
    version_ok = bool(headers) and all(
        h.get("anthropic-version") == anthropic_compat.ANTHROPIC_VERSION for h in headers)
    beta_ok = all((h.get("anthropic-beta") == args.beta) if args.beta
                  else ("anthropic-beta" not in h) for h in headers)
    auth_ok = bool(headers) and all(h.get("authorization_present") for h in headers)
    tools_ok = cap.request.tools_sent
    header_json = json.dumps(headers)
    header_clean = not (KEY_SHAPED.search(header_json) or SECRET_VALUE_RE.search(header_json))
    print(f"HEADER_FORWARD count={len(headers)} anthropic_version="
          f"{'yes' if version_ok else 'no'} beta={'yes' if args.beta and beta_ok else 'not_configured'} "
          f"authorization_present={'yes' if auth_ok else 'no'} tools_sent={'yes' if tools_ok else 'no'} "
          f"redacted={'yes' if header_clean else 'no'}")
    for name, ok in (("version_header", version_ok), ("beta_header", beta_ok),
                     ("authorization_header", auth_ok), ("tools_payload", tools_ok),
                     ("header_redaction", header_clean)):
        if not ok:
            problems.append(name)

    costs = summary(root)
    p = root / "cost.json"
    try:
        rows = json.loads(p.read_text()) if p.is_file() else []
    except (OSError, ValueError):
        rows = []
    zai_rows = [x for x in rows if x.get("provider") == "zai"]
    tokens = sum(int(x.get("tokens_in", 0)) + int(x.get("tokens_out", 0)) for x in zai_rows)
    cost_ok = (bool(zai_rows) and tokens > 0 and
               any(float(x.get("cost_units", 0)) > 0 for x in zai_rows) and
               costs["external_calls"] >= 1)
    leaks = text_leaks(root)
    if not cost_ok:
        problems.append("no_external_cost_row")
    if leaks:
        problems.append("redaction_leak")
    ok = not problems and r.select_frontier() is None
    print(f"EXTERNAL_RESULT ok={'yes' if ok else 'no'} provider=zai "
          f"calls={len(zai_rows)} tokens={tokens} toolset={'yes' if tools_ok else 'no'} "
          f"anthropic_version={'yes' if version_ok else 'no'} "
          f"beta_forwarded={'yes' if args.beta and beta_ok else 'no'} "
          f"redaction={'CLEAN' if not leaks else 'LEAK'} "
          f"problems={','.join(problems) or 'none'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
