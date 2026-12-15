#!/usr/bin/env python3
"""In-job multi-model cost drive: one real, public-text call per role.

Uses the shared provider-aware router and adapters (never a duplicate ranker).
`cost.json` is the evidence: measured tokens/latency/cost units per route.
External calls are gated by config/providers.json + the probe verdict, and only
public task text is ever sent; no screen-derived content leaves the cluster.

    python3 -I -B jobs/cost_probe.py --run-root "$RUN_ROOT"
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
for d in ("mcp", "router", "agent", "router/adapters"):
    sys.path.insert(0, str(PROJECT / d))
from events import summary  # noqa: E402
from providers import external_calls, load as load_providers  # noqa: E402
from router import Router, frontier_enabled_from_config  # noqa: E402
from loop import chat, load_catalog  # noqa: E402

# Public, non-sensitive task text only. No image/frame/DOM/a11y content.
PUBLIC_TASKS = {
    "planning": "In one short sentence, describe what a Slurm job array is.",
    "control": "Name one read-only MCP tool namespace used to inspect a desktop.",
    "perception": "In one short sentence, describe what a coordinate scale factor does.",
    "summarize": "Summarize 'a green exit code is not a result' in under ten words.",
    "science": "In one short sentence, explain why a critical point needs validation.",
    "browser": "",  # deliberately not a model role
}
ROLES = [r for r in PUBLIC_TASKS if PUBLIC_TASKS[r]]
MIN_ROLES, MIN_ROUTES, MIN_CALLS = 4, 3, 4


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    ap.add_argument("--require-external", action="store_true",
                    help="additively require a measured real GLM call")
    args = ap.parse_args()
    root = Path(args.run_root)
    providers, defaults = load_providers()
    by_id = {p["id"]: p for p in providers}
    if args.require_external:
        # Fail closed BEFORE any call if the zai route cannot resolve a model;
        # otherwise an Aleph-only run could look green.
        zai = by_id.get("zai", {})
        model = os.environ.get("DESKMCP_PROVIDER_ZAI_MODEL", "") or zai.get("model", "")
        gate = bool(zai.get("usable")) and bool(model)
        print(f"EXTERNAL_MODEL_GATE={'PASS' if gate else 'FAIL'} "
              f"usable={bool(zai.get('usable'))}")
        if not gate:
            return 1
    catalog = load_catalog(root)
    r = Router({"models": catalog}, frontier_enabled=frontier_enabled_from_config(),
               providers=providers, defaults=defaults,
               external_calls=external_calls({"defaults": defaults}))
    assert not any("base64" in t or "image_url" in t for t in PUBLIC_TASKS.values())
    failures = []
    for i, role in enumerate(ROLES):
        routes = []
        for x in r.fallback_routes(role, limit=6):
            x = dict(x)
            x["_entry"] = by_id.get(x["provider"])
            routes.append(x)
        # Weighted round-robin across the live route list: start each role at a
        # different offset so one real task actually splits across models.
        # Starting every role at route[0] silently sent all 5 calls to one model
        # in 2985968, even though 6 distinct routes were available.
        offset = i % max(len(routes), 1)
        routes = routes[offset:] + routes[:offset]
        print(f"COST_ROUTE_OFFSET role={role} offset={offset} available={len(routes)}")
        messages = [{"role": "system", "content": "Answer briefly and factually."},
                    {"role": "user", "content": PUBLIC_TASKS[role]}]
        try:
            _body, _headers, route = chat(messages, [], routes, deadline=60,
                                          run_root=str(root))
            print(f"COST_CALL role={role} provider={route['provider']} "
                  f"model={route['model']} endpoint={route['endpoint']} "
                  f"external={route['external']}")
        except RuntimeError as exc:
            failures.append(role)
            print(f"COST_CALL role={role} failed={type(exc).__name__}")
        # Deliberate step offset so weighted cost splitting is exercised.
        if role == "control" and routes:
            alt = r.route("control", step=i + 3)
            print(f"COST_SPLIT_STEP role=control provider={alt['provider'] if alt else 'none'} "
                  f"model={alt['model'] if alt else 'none'}")
    costs = summary(root)
    ok = (costs["calls"] >= MIN_CALLS and len(costs["roles"]) >= MIN_ROLES and
          len(costs["routes"]) >= MIN_ROUTES and costs["total_cost_units"] > 0 and
          r.select_frontier() is None)
    if args.require_external:
        ok = ok and "zai" in costs["providers"] and \
            costs["external_calls"] >= 1 and len(costs["providers"]) >= 2
    print(f"COST_RESULT calls={costs['calls']} roles={len(costs['roles'])} "
          f"providers={len(costs['providers'])} routes={len(costs['routes'])} "
          f"external_calls={costs['external_calls']} public_text_only=true "
          f"cost_units={costs['total_cost_units']} failed={','.join(failures) or 'none'}")
    print(f"COST_GATE={'PASS' if ok else 'FAIL'} "
          f"min_roles={MIN_ROLES} min_routes={MIN_ROUTES} min_calls={MIN_CALLS} "
          f"require_external={'yes' if args.require_external else 'no'} frontier=off")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
