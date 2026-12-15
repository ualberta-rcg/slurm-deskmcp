#!/usr/bin/env python3
"""Anthropic-compatible messages adapter (`/anthropic` / `/v1/messages`).

Kept SEPARATE from openai_compat.py: different headers, tool schema, system
prompt placement and content blocks. No Anthropic SDK is installed on the
compute image; this is stdlib HTTP against the provider's documented shape.
`ANTHROPIC_AUTH_TOKEN` is read as an env value ONLY to build the header for
this request; never logged or persisted.

    chat(provider_entry, model, messages, tools, ...) -> (body, safe_headers)
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from providers import key  # noqa: E402

ANTHROPIC_VERSION = "2023-06-01"
BETA_TOKEN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def beta_headers():
    """Opt-in public anthropic-beta tokens; env NAME holds no credential."""
    tokens = [t.strip() for t in
              os.environ.get("DESKMCP_PROVIDER_ZAI_BETA", "").split(",") if t.strip()]
    if any(not BETA_TOKEN.fullmatch(t) for t in tokens):
        raise RuntimeError("invalid DESKMCP_PROVIDER_ZAI_BETA token")
    return ",".join(tokens)


def normalized_headers(headers):
    """Safe view for probes: names/values only, Authorization as presence."""
    out = {}
    for name, value in (headers or {}).items():
        low = str(name).lower()
        if low in ("authorization", "x-api-key"):
            out["authorization_present"] = True
        else:
            out[low] = str(value)[:120]
    return out


def normalize_tools(tools):
    """OpenAI-shaped MCP tool specs -> Anthropic tool defs (no SDK)."""
    out = []
    for t in tools or []:
        if not t.get("name"):
            continue
        spec = t.get("inputSchema") or t.get("parameters") or \
            {"type": "object", "properties": {}}
        out.append({"name": t["name"], "description": t.get("description", ""),
                    "input_schema": spec})
    return out


def normalize_messages(messages):
    """Lift the leading system message out; keep user/assistant/tool roles."""
    system, rest = "", []
    for m in messages or []:
        if m.get("role") == "system":
            system = (system + "\n" + str(m.get("content", ""))).strip()
            continue
        role = m.get("role")
        if role == "tool":
            rest.append({"role": "user", "content": [{"type": "tool_result",
                         "tool_use_id": m.get("tool_call_id", ""),
                         "content": str(m.get("content", ""))[:8000]}]})
        elif role == "assistant" and m.get("tool_calls"):
            blocks = ([{"type": "text", "text": str(m.get("content", ""))}]
                      if m.get("content") else [])
            for c in m["tool_calls"]:
                fn = c.get("function", {})
                try:
                    inp = json.loads(fn.get("arguments", "{}"))
                except ValueError:
                    inp = {}
                blocks.append({"type": "tool_use", "id": c.get("id", ""),
                               "name": fn.get("name", ""), "input": inp})
            rest.append({"role": "assistant", "content": blocks})
        elif role in ("user", "assistant"):
            rest.append({"role": role, "content": str(m.get("content", ""))})
    return system, rest


def chat(entry, model, messages, tools=None, *, max_tokens=1024,
         temperature=0.2, timeout=120):
    secret = key(entry)
    if not secret:
        raise RuntimeError(f"{entry['api_key_env']} not present in this job's environment")
    system, rest = normalize_messages(messages)
    payload = {"model": model, "max_tokens": max_tokens, "temperature": temperature,
               "messages": rest}
    if system:
        payload["system"] = system
    norm = normalize_tools(tools)
    if norm:
        payload["tools"] = norm
    url = entry["base_url"].rstrip("/") + entry.get("chat_path", "/v1/messages")
    headers = {"Content-Type": "application/json", "Accept": "application/json",
               "anthropic-version": ANTHROPIC_VERSION}
    beta = beta_headers()
    if beta:
        headers["anthropic-beta"] = beta
    # ANTHROPIC_AUTH_TOKEN implies a bearer header; x-api-key is opt-in via conf.
    if entry.get("auth_header") == "x-api-key":
        headers["x-api-key"] = secret
    else:
        headers["Authorization"] = "Bearer " + secret
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read(4 << 20))
    return normalize(body), {"provider": entry["id"], "kind": "anthropic_compat"}


def normalize(body):
    """Content blocks -> OpenAI-shaped message so agent/loop.py stays simple."""
    out = dict(body) if isinstance(body, dict) else {}
    blocks = out.get("content") or []
    text, calls = "", []
    for b in blocks if isinstance(blocks, list) else []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text":
            text += str(b.get("text", ""))
        elif b.get("type") == "tool_use":
            calls.append({"id": b.get("id", ""), "type": "function",
                          "function": {"name": b.get("name", ""),
                                       "arguments": json.dumps(b.get("input") or {})}})
    usage = out.get("usage") or {}
    return {"choices": [{"message": {"role": "assistant", "content": text,
                                     "tool_calls": calls}}],
            "usage": {"input_tokens": int(usage.get("input_tokens") or 0),
                      "output_tokens": int(usage.get("output_tokens") or 0)},
            "stop_reason": out.get("stop_reason", "")}
