#!/usr/bin/env python3
"""Fetch and sanitize Aleph's live model catalog into $RUN_ROOT/catalog.json.

Runs INSIDE the Slurm job. Standard library only. `TYK_KEY` comes from the
job's own environment; this module never reads ~/.aleph_tyk.env, never prints
the key, and never writes it into the JSON. Catalog membership is kept distinct
from readiness (`ready`/`scaled_up`/`scaling`).

Documented entry shape: /scratch/rahimk/repos/aleph/gateway/app/gateway.py:1507
(_model_entry) plus the capabilities block around 1561-1567.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

FIELDS = ("id", "type", "endpoint", "capabilities", "input_map", "custom_params",
          "endpoints", "context_window", "max_completion_tokens", "ready",
          "scaled_up", "replicas", "scaling", "resources", "tags", "license")
CAPABILITIES = ("vision", "video", "tools", "reasoning", "system_prompt")


def api_key():
    return os.environ.get("TYK_KEY", "")


def fetch(base_url=None, timeout=30):
    base = (base_url or os.environ.get("ALEPH_BASE_URL",
            "https://inference.vulcan.alliancecan.ca")).rstrip("/")
    key = api_key()
    if not key:
        raise RuntimeError("TYK_KEY not present in this job's environment")
    req = urllib.request.Request(base + "/v1/models?all=true", method="GET",
        headers={"Accept": "application/json", "Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read(4 << 20))


def sanitize(raw):
    """Keep only documented, non-secret fields from the gateway response."""
    if isinstance(raw, dict):
        entries = raw.get("data", raw.get("models", []))
    else:
        entries = raw
    out = []
    for e in entries if isinstance(entries, list) else []:
        if not isinstance(e, dict):
            continue
        item = {k: e.get(k) for k in FIELDS if k in e}
        caps = e.get("capabilities") or {}
        item["capabilities"] = {c: bool(caps.get(c)) for c in CAPABILITIES}
        endpoints = e.get("endpoints") or {}
        if not item.get("endpoint") and isinstance(endpoints, dict):
            item["endpoint"] = endpoints.get("primary")
        # Drop any unexpected fields that could carry a key or internal host.
        out.append(item)
    return {"source": "/v1/models?all=true", "models": out}


def index_by_capability(catalog):
    entries = catalog.get("models", []) if isinstance(catalog, dict) else catalog
    index = {}
    for e in entries:
        for cap, on in (e.get("capabilities") or {}).items():
            if on:
                index.setdefault(cap, []).append(e)
    for cap in index:
        index[cap].sort(key=lambda e: (
            not e.get("ready", False),
            not e.get("scaled_up", False),
            bool((e.get("scaling") or {}).get("scale_to_zero", False)),
            -(e.get("context_window") or 0)))
    return index


def load_catalog(path):
    return json.loads(Path(path).read_text())


def mark_always_up(catalog, provider="aleph", cost_class="on_cluster"):
    """`?all=true` readiness facts -> explicit always-up + provider/cost fields.

    Bare `/v1/models` lists chat-only always-up models; the `?all=true` detail
    adds `ready`/`scaled_up`/`scaling.scale_to_zero`. No readiness is inferred.
    """
    for e in catalog.get("models", []):
        scaling = e.get("scaling") or {}
        e["provider"] = provider
        e["cost_class"] = cost_class
        e["always_up"] = bool(e.get("ready") and e.get("scaled_up") and
                              not scaling.get("scale_to_zero", False))
        if not e.get("endpoint"):
            e["endpoint"] = "/v1/chat/completions"
    return catalog


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--base-url", default=None)
    ap.add_argument("--always-up", action="store_true")
    args = ap.parse_args()
    try:
        catalog = sanitize(fetch(args.base_url))
    except (OSError, urllib.error.HTTPError, ValueError, RuntimeError) as exc:
        print(f"CATALOG=failed reason={type(exc).__name__}")
        return 1
    if args.always_up:
        mark_always_up(catalog)
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(catalog, indent=2, sort_keys=True) + "\n")
    os.chmod(path, 0o600)
    idx = index_by_capability(catalog)
    print(f"CATALOG=ok models={len(catalog['models'])} "
          f"tools={len(idx.get('tools', []))} vision={len(idx.get('vision', []))} "
          f"reasoning={len(idx.get('reasoning', []))} "
          f"always_up={sum(bool(e.get('always_up')) for e in catalog['models'])} out={path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
