#!/usr/bin/env python3
"""In-job multi-model route probe over the sanitized live Aleph catalog.

No credentials are read from files here: TYK_KEY comes from the job environment
and is only used as a child-request header, never printed. Runs inside a Slurm
job (never on the login node), with bounded retries from router/retry.py.

    python3 -I router/route_probe.py --catalog "$RUN_ROOT/catalog.json" \
      --out "$RUN_ROOT/router_probe.json"
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalog import load_catalog  # noqa: E402
from retry import decide  # noqa: E402
from router import Router, frontier_enabled_from_config  # noqa: E402

BASE_URL = os.environ.get("ALEPH_BASE_URL", "https://inference.vulcan.alliancecan.ca")
ENDPOINT = "/v1/chat/completions"
PROMPT = "Reply with the single word OK."
ROLES = ("planning", "summarize", "perception", "science")


def post(model, key, timeout=45):
    payload = {"model": model, "messages": [{"role": "user", "content": PROMPT}],
               "max_tokens": 16, "temperature": 0}
    req = urllib.request.Request(BASE_URL.rstrip("/") + ENDPOINT,
        data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key, "Accept": "application/json"})
    started = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read(1 << 16))
            return resp.status, body, dict(resp.headers), int((time.monotonic()-started)*1000)
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read(1 << 16) or b"{}")
        except (ValueError, OSError):
            body = {}
        return exc.code, body, dict(exc.headers), int((time.monotonic()-started)*1000)


def probe(model, key, deadline=30):
    started = time.monotonic()
    attempts = []
    while True:
        status, body, headers, latency = post(model, key)
        d = decide(status, body, headers, elapsed=time.monotonic()-started,
                   deadline=deadline)
        err = body.get("error", body) if isinstance(body, dict) else {}
        attempts.append({"status": status, "latency_ms": latency,
                         "code": err.get("code", "") if isinstance(err, dict) else "",
                         "decision": d.action, "wait_seconds": d.wait_seconds})
        if d.action == "retry":
            time.sleep(min(d.wait_seconds, 5.0))
            continue
        break
    return {"model": model, "endpoint": ENDPOINT,
            "success": status == 200 and bool(body.get("choices")),
            "attempts": attempts}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-calls", type=int, default=3)
    args = ap.parse_args()
    key = os.environ.get("TYK_KEY", "")
    if not key:
        print("ROUTER_PROBE=failed reason=no-TYK_KEY-in-job")
        return 1
    catalog = load_catalog(args.catalog)
    r = Router(catalog, frontier_enabled=frontier_enabled_from_config())
    roles = []
    for role in ROLES:
        entry = r.select(role)
        roles.append({"role": role, "model": entry.get("id") if entry else None,
                      "endpoint": r.endpoint_for(entry)["endpoint"] if entry else None})
    chain = [e.get("id") for e in r.fallback_chain("planning") if e.get("id")]
    models = list(dict.fromkeys(chain))[:args.max_calls]
    calls = [probe(m, key) for m in models]
    result = {"job_id": os.environ.get("SLURM_JOB_ID", "unknown"),
              "catalog_models": len(catalog.get("models", [])),
              "roles": roles, "fallback_chain": chain, "calls": calls,
              "frontier": r.select_frontier(),
              "distinct_models_attempted": len(models),
              "successes": sum(c["success"] for c in calls)}
    out = Path(args.out)
    out.write_text(json.dumps(result, indent=2) + "\n")
    os.chmod(out, 0o600)
    for c in calls:
        print(f"ROUTER_PROBE model={c['model']} success={c['success']} "
              f"attempts={len(c['attempts'])} "
              f"status={c['attempts'][-1]['status']} code={c['attempts'][-1]['code']}")
    print(f"ROUTER_PROBE_RESULT roles={len(roles)} distinct={len(models)} "
          f"successes={result['successes']} frontier={r.select_frontier()}")
    return 0 if len(models) >= 3 and result["successes"] >= 1 else 1


if __name__ == "__main__":
    sys.exit(main())
