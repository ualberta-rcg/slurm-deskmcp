#!/usr/bin/env python3
"""OpenAI-compatible `/v1/chat/completions` adapter (Aleph + generic template).

Standard library only. `TYK_KEY`/`DESKMCP_OPENAI_COMPAT_KEY` is read as an env
value ONLY to build this request's Authorization header; never logged or
persisted. No Anthropic SDK or /anthropic code belongs in this file.

    chat(provider_entry, model, messages, tools, ...) -> (body, safe_headers)
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from providers import key  # noqa: E402


def normalize_tools(tools):
    return [{"type": "function", "function": {
        "name": t.get("name", ""), "description": t.get("description", ""),
        "parameters": t.get("inputSchema") or t.get("parameters") or
        {"type": "object", "properties": {}}}}
        for t in tools or [] if t.get("name")]


def chat(entry, model, messages, tools=None, *, max_tokens=1024,
         temperature=0.2, timeout=120):
    secret = key(entry)
    if not secret:
        raise RuntimeError(f"{entry['api_key_env']} not present in this job's environment")
    payload = {"model": model, "messages": list(messages),
               "max_tokens": max_tokens, "temperature": temperature}
    norm = normalize_tools(tools)
    if norm:
        payload["tools"] = norm
        payload["tool_choice"] = "auto"
    url = entry["base_url"].rstrip("/") + entry.get("chat_path", "/v1/chat/completions")
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json",
                 "Authorization": "Bearer " + secret})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read(4 << 20))
    return normalize(body), {"provider": entry["id"], "kind": "openai_compat"}


def normalize(body):
    """Passthrough with a stable usage shape for cost accounting."""
    out = dict(body) if isinstance(body, dict) else {}
    usage = out.get("usage") or {}
    out["usage"] = {"input_tokens": int(usage.get("prompt_tokens") or 0),
                    "output_tokens": int(usage.get("completion_tokens") or 0)}
    choices = out.get("choices") or []
    msg = choices[0].get("message", {}) if choices and isinstance(choices[0], dict) else {}
    out["choices"] = [{"message": {"role": "assistant",
                                   "content": msg.get("content") or "",
                                   "tool_calls": msg.get("tool_calls") or []}}]
    return out
