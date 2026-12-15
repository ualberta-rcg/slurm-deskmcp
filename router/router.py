#!/usr/bin/env python3
"""Capability-based model selection over the sanitized Aleph catalog.

Provider-neutral layer (Aleph /v1 OpenAI-compatible + /anthropic adapter live
elsewhere). No Anthropic SDK calls here. The `frontier` route is an interface
only: it returns None while config/external_providers.yml has enabled: false.

    python3 -I router/router.py --catalog "$RUN_ROOT/catalog.json" --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalog import index_by_capability, load_catalog  # noqa: E402
import providers as provider_conf  # noqa: E402

PROJECT = Path(__file__).resolve().parent.parent

# Role -> capability + ranking. Mirrors config/MODEL_POLICY.md.
RULES = {
    "planning": {"capability": "tools", "prefer": "context_window"},
    "summarize": {"capability": "tools", "prefer": "cheap"},
    "perception": {"capability": "vision", "prefer": "ready"},
    "science": {"capability": "tools", "prefer": "science_endpoint"},
    # GLM/control when probed reachable and DESKMCP_EXTERNAL_CALLS=1, else a
    # tools-capable always-up Aleph model. Mirrors router/policy.yaml.
    "control": {"capability": "tools", "prefer": "ready"},
}


class Router:
    def __init__(self, catalog, frontier_enabled=False, providers=None, defaults=None,
                 external_calls=False):
        self.catalog = catalog
        self.frontier_enabled = bool(frontier_enabled)
        self.capability_index = index_by_capability(catalog)
        self.providers = list(providers or [])
        self.defaults = defaults or {}
        self.external_calls = bool(external_calls)

    @classmethod
    def from_file(cls, path, frontier_enabled=False, providers=None, defaults=None,
                  external_calls=False):
        return cls(load_catalog(path), frontier_enabled=frontier_enabled,
                   providers=providers, defaults=defaults,
                   external_calls=external_calls)

    def select(self, role="planning", capability=None, budget=None):
        """Return a model entry for a role, or None. Browser/desktop actions
        are client-side MCP tools and deliberately have no model here."""
        if role in ("browser", "desktop", "action"):
            return None
        rule = RULES.get(role, RULES["planning"])
        cap = capability or rule["capability"]
        candidates = list(self.capability_index.get(cap, []))
        if budget:
            candidates = [e for e in candidates if self._within_budget(e, budget)]
        if rule["prefer"] == "science_endpoint":
            science = [e for e in candidates
                       if str(e.get("endpoint", "")).startswith("/v1/science")
                       or "science" in (e.get("tags") or [])]
            candidates = science or candidates
        elif rule["prefer"] == "cheap":
            candidates.sort(key=lambda e: (e.get("context_window") or 0))
        elif rule["prefer"] == "context_window":
            candidates.sort(key=lambda e: -(e.get("context_window") or 0))
        return candidates[0] if candidates else None

    def fallback_chain(self, role="planning"):
        return [e for e in self.capability_index.get(RULES.get(role, RULES["planning"])
                ["capability"], [])]

    @staticmethod
    def _within_budget(entry, budget):
        """Budget is a dict with optional min_context_tokens and prefer_ready."""
        if "min_context_tokens" in budget:
            if (entry.get("context_window") or 0) < int(budget["min_context_tokens"]):
                return False
        if budget.get("prefer_ready") == "only" and not entry.get("ready"):
            return False
        return True

    def usable_providers(self):
        return [p for p in self.providers if p.get("usable")]

    def _provider_sequence(self, role):
        """Weighted, deterministic round-robin across providers supporting a role."""
        split = provider_conf.cost_split(self.defaults)
        seq = []
        for p in self.usable_providers():
            if role not in (p.get("roles") or []):
                continue
            seq += [p] * max(0, int(split.get(p["id"], p.get("weight", 0))))
        return seq

    def _model_for(self, role, provider):
        override = provider_conf.role_models().get(role, "")
        if provider["id"] != "aleph":
            eid = provider_conf._env_id(provider["id"])
            return (os.environ.get(f"DESKMCP_PROVIDER_{eid}_MODEL") or override or
                    provider.get("model", ""))
        cap = RULES.get(role, RULES["planning"])["capability"]
        entries = list(self.capability_index.get(cap, []))
        if provider.get("always_up_only") or os.environ.get("DESKMCP_ALWAYS_UP_ONLY") == "1":
            always = [e for e in entries if e.get("ready") and e.get("scaled_up") and
                      not (e.get("scaling") or {}).get("scale_to_zero", False)]
            entries = always or entries
        if override:
            return override
        return entries[0].get("id", "") if entries else ""

    def route(self, role="planning", step=0):
        """One provider-aware route dict; other AIs see this via router.report."""
        if role in ("browser", "desktop", "action"):
            return None
        seq = self._provider_sequence(role)
        if not seq:
            return None
        for offset in range(len(seq)):
            p = seq[(step + offset) % len(seq)]
            model = self._model_for(role, p)
            if not model:
                continue
            return {"provider": p["id"], "model": model, "kind": p["kind"],
                    "role": role, "capability": RULES.get(role, RULES["planning"])["capability"],
                    "endpoint": (p.get("chat_path") or "/v1/chat/completions"),
                    "base_url_configured": bool(p.get("base_url")),
                    "api_key_env": p["api_key_env"], "key_present": p.get("key_present", False),
                    "external": bool(p.get("external")),
                    "cost_class": p.get("cost_class", ""), "weight": p.get("weight", 0)}
        return None

    def fallback_routes(self, role="planning", limit=6):
        """Routes spanning providers, ending on capability-equivalent Aleph models."""
        out, seen = [], set()
        seq = self._provider_sequence(role)
        for i in range(max(len(seq), 1)):
            r = self.route(role, step=i)
            if r and (r["provider"], r["model"]) not in seen:
                seen.add((r["provider"], r["model"]))
                out.append(r)
        on_cluster = next((p for p in self.usable_providers() if p["id"] == "aleph"), None)
        if on_cluster:
            cap = RULES.get(role, RULES["planning"])["capability"]
            for e in self.capability_index.get(cap, []):
                key = ("aleph", e.get("id", ""))
                if key in seen or not e.get("id"):
                    continue
                seen.add(key)
                out.append({"provider": "aleph", "model": e["id"],
                            "kind": on_cluster["kind"], "role": role, "capability": cap,
                            "endpoint": self.endpoint_for(e)["endpoint"],
                            "base_url_configured": True,
                            "api_key_env": on_cluster["api_key_env"],
                            "key_present": on_cluster.get("key_present", False),
                            "external": False, "cost_class": "on_cluster",
                            "weight": on_cluster.get("weight", 0)})
        return out[:limit]

    @staticmethod
    def endpoint_for(entry):
        """Honor endpoints.primary / input_map without inventing a schema."""
        endpoints = entry.get("endpoints") or {}
        primary = endpoints.get("primary") if isinstance(endpoints, dict) else None
        return {"endpoint": entry.get("endpoint") or primary or "/v1/chat/completions",
                "input_map": entry.get("input_map") or {},
                "custom_params": entry.get("custom_params") or {},
                "max_completion_tokens": entry.get("max_completion_tokens")}

    def select_frontier(self):
        """Explicitly gated: no external provider call is made from this module."""
        return None if not self.frontier_enabled else {
            "provider": "anthropic", "model": "claude-opus-5-5",
            "status": "requires docs/APPROVAL.md sign-off"}


def frontier_enabled_from_config():
    """Read only the `enabled:` toggle; no general YAML parser needed."""
    path = PROJECT / "config" / "external_providers.yml"
    if not path.is_file():
        return False
    for line in path.read_text().splitlines():
        s = line.strip()
        if s.startswith("enabled:"):
            return s.split(":", 1)[1].strip().lower() in ("true", "yes", "1")
    return False


def self_test():
    catalog = {"models": [
        {"id": "qwen3-235b", "endpoint": "/v1/chat/completions",
         "capabilities": {"tools": True}, "context_window": 131072,
         "ready": True, "scaled_up": True, "scaling": {"scale_to_zero": False}},
        {"id": "qwen25-vl-7b", "endpoint": "/v1/vision/chat",
         "capabilities": {"vision": True, "tools": True}, "context_window": 32768,
         "ready": True, "scaled_up": True},
        {"id": "gpt-oss-20b", "endpoint": "/v1/chat/completions",
         "capabilities": {"tools": True, "reasoning": True}, "context_window": 8192,
         "ready": False, "scaled_up": False}]}
    r = Router(catalog)
    assert r.select("planning")["id"] == "qwen3-235b"
    assert r.select("perception")["id"] == "qwen25-vl-7b"
    assert r.select("desktop") is None
    assert r.select_frontier() is None, "frontier route must be off by default"
    assert len(r.fallback_chain("planning")) == 3
    assert r.endpoint_for(r.select("planning"))["endpoint"] == "/v1/chat/completions"
    assert frontier_enabled_from_config() is False
    assert "control" in RULES
    provs = [{"id": "aleph", "kind": "openai_compat", "usable": True,
              "api_key_env": "TYK_KEY", "key_present": True, "always_up_only": True,
              "roles": ["control"], "weight": 3, "external": False,
              "cost_class": "on_cluster", "chat_path": "/v1/chat/completions",
              "base_url": "https://inference.vulcan.alliancecan.ca"},
             {"id": "zai", "kind": "anthropic_compat", "usable": True,
              "api_key_env": "ANTHROPIC_AUTH_TOKEN", "key_present": True,
              "always_up_only": False, "roles": ["control"], "weight": 1,
              "external": True, "cost_class": "external",
              "model": "glm-5.3", "chat_path": "/v1/messages",
              "base_url": "https://example.invalid"}]
    pr = Router(catalog, providers=provs, defaults={"cost_split": {"aleph": 3, "zai": 1}})
    routes = pr.fallback_routes("control")
    assert routes[0]["provider"] == "aleph"
    assert any(x["provider"] == "zai" and x["model"] for x in routes)
    assert pr.route("control", step=3)["provider"] == "zai"
    print("ROUTER_SELF_TEST=PASS")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", default="")
    ap.add_argument("--role", default="planning")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if not args.catalog:
        ap.error("--catalog is required unless --self-test")
    provs, defaults = provider_conf.load()
    r = Router.from_file(args.catalog, frontier_enabled=frontier_enabled_from_config(),
                         providers=provs, defaults=defaults,
                         external_calls=provider_conf.external_calls({"defaults": defaults}))
    e = r.select(args.role)
    print(json.dumps({"role": args.role, "selected": e.get("id") if e else None,
                      "endpoint": r.endpoint_for(e) if e else None,
                      "route": r.route(args.role),
                      "fallback_routes": r.fallback_routes(args.role),
                      "providers": provider_conf.redacted_view(provs),
                      "frontier": r.select_frontier()}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
