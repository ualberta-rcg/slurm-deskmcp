#!/usr/bin/env python3
"""Bounded retry + capability-equivalent fallback for Aleph calls.

Documented gateway failures (see the approved plan's Multi-model router):
  503 model_scaled_to_zero / model_not_ready -> honor Retry-After, bounded
  503 insufficient_capacity                 -> do not spin, fall back now
  400 tools_unsupported    -> drop tools (`_tools_unsupported_error`, gateway.py:2213)
  400 vision_unsupported   -> fall back (`_vision_unsupported_error`, gateway.py:2225)
  401 / 404                -> no retry (key rights / unknown model)

    python3 -I router/retry.py --self-test
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from router import Router  # noqa: E402

DEFAULT_DEADLINE = 180  # config/guardrails.yml bounded_retry_deadline_seconds


@dataclass
class RetryDecision:
    action: str                 # "retry" | "fallback" | "drop_tools" | "fail"
    wait_seconds: float = 0.0
    reason: str = ""
    detail: dict = field(default_factory=dict)


def decide(status, body=None, headers=None, elapsed=0.0, deadline=DEFAULT_DEADLINE,
           on_cluster=True):
    """Pure decision function; no sleeping and no network here.

    `on_cluster=False` scopes retries for external providers: an empty-code 503
    is an Aleph cold-start signal, but a generic external 503 must fall back
    instead of spinning on Retry-After.
    """
    body = body or {}
    headers = headers or {}
    err = body.get("error", body) if isinstance(body, dict) else {}
    code = err.get("code", "") if isinstance(err, dict) else ""
    retryable = elapsed < deadline

    if status == 503 and not on_cluster and code == "":
        return RetryDecision("fallback", reason="external 503 without a cold-start code")
    if status == 503 and code in ("model_scaled_to_zero", "model_not_ready", ""):
        if not retryable:
            return RetryDecision("fallback", reason="retry deadline exceeded", detail={"code": code})
        try:
            wait = min(max(float(headers.get("Retry-After", "5")), 0.0), 30.0)
        except (TypeError, ValueError):
            wait = 5.0
        return RetryDecision("retry", wait_seconds=wait,
                             reason=f"cold start: {code or '503'}", detail={"code": code})
    if status == 503 and code == "insufficient_capacity":
        return RetryDecision("fallback", reason="no pod started; do not spin", detail={"code": code})
    if status == 400 and code in ("tools_unsupported", "vision_unsupported"):
        return RetryDecision("drop_tools" if code == "tools_unsupported" else "fallback",
                             reason=f"card capability mismatch: {code}", detail={"code": code})
    if status in (401, 404):
        return RetryDecision("fail", reason="key rights or unknown model; no retry")
    return RetryDecision("fail", reason=f"unhandled status {status}")


def call_with_fallback(fn, router: Router, role="planning", *, model=None,
                       deadline=DEFAULT_DEADLINE, sleep=time.sleep, on_cluster=True):
    """fn(model, drop_tools) -> (status, body, headers). Never logs headers."""
    chain = ([model] if model else []) + [e.get("id") for e in router.fallback_chain(role)]
    seen = set()
    started = time.monotonic()
    events = []
    for candidate in chain:
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        drop_tools = False
        while True:
            status, body, headers = fn(candidate, drop_tools)
            d = decide(status, body, headers, elapsed=time.monotonic() - started,
                       deadline=deadline, on_cluster=on_cluster)
            events.append({"model": candidate, "status": status, "action": d.action})
            if d.action == "retry":
                sleep(d.wait_seconds)
                continue
            if d.action == "drop_tools" and not drop_tools:
                drop_tools = True
                continue
            if status < 400:
                return {"ok": True, "model": candidate, "body": body, "events": events}
            break
    return {"ok": False, "model": None, "body": {}, "events": events}


def self_test():
    r = Router({"models": [
        {"id": "a", "capabilities": {"tools": True}, "ready": True, "scaled_up": True},
        {"id": "b", "capabilities": {"tools": True}}]})
    assert decide(503, {"error": {"code": "model_scaled_to_zero"}},
                  {"Retry-After": "7"}).wait_seconds == 7
    assert decide(503, {"error": {"code": "insufficient_capacity"}}).action == "fallback"
    assert decide(401, {}).action == "fail"
    assert decide(400, {"error": {"code": "tools_unsupported"}}).action == "drop_tools"
    assert decide(400, {"error": {"code": "vision_unsupported"}}).action == "fallback"
    assert decide(503, {"error": {"code": "model_not_ready"}}, elapsed=999).action == "fallback"
    assert decide(503, {}, on_cluster=False).action == "fallback"
    assert decide(503, {}, on_cluster=True).action == "retry"

    calls = []
    def fake(model, drop_tools):
        calls.append((model, drop_tools))
        if model == "a":
            return 503, {"error": {"code": "insufficient_capacity"}}, {}
        return 200, {"choices": []}, {}
    out = call_with_fallback(fake, r, role="planning", sleep=lambda _: None)
    assert out["ok"] and out["model"] == "b" and len(calls) == 2
    print("RETRY_SELF_TEST=PASS")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--status", type=int, default=0)
    ap.add_argument("--code", default="")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    print(json.dumps(decide(args.status, {"error": {"code": args.code}}).__dict__, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
