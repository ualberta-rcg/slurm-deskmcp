#!/usr/bin/env python3
"""In-job headful Chrome search through the deskmcp MCP tools + CDP readback.

Runs INSIDE jobs/web_search.sbatch after the allocated desktop, Chrome/CDP and
MCP sidecar are up. Reuses mcp/extra_tests.py:Suite.browse() (browser.open ->
browser.activate through MCP, then Runtime.evaluate DOM readback and
Page.captureScreenshot), and adds the v2 cdp capability group tools
(browser.dom / browser.snapshot / browser.screenshot) on the same target.

Page text from the open web is untrusted DATA: bounded, scrubbed, hashed, never
executed and never sent to a model. Standard library only.

    python3 -I -B mcp/web_search.py --url http://127.0.0.1:$MCP_PORT/mcp \
        --run-root "$RUN_ROOT" --query pixhawk
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PROJECT / "evals"))
from cdp import page_targets, version  # noqa: E402
from client import scrub  # noqa: E402
from extra_tests import Suite  # noqa: E402
from apps_checkers import capability_groups  # noqa: E402


def call_tool(suite, name, args=None):
    """extra_tests.Suite.call returns (payload, event); unwrap the payload."""
    payload, _event = suite.call(name, args or {})
    return payload if isinstance(payload, dict) else {}


def search_urls(query):
    q = urllib.parse.quote_plus(query)
    return [
        ("amazon", f"https://www.amazon.com/s?k={q}"),
        ("amazon_ca", f"https://www.amazon.ca/s?k={q}"),
        ("web", f"https://duckduckgo.com/?q={q}"),
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    ap.add_argument("--query", default="pixhawk")
    args = ap.parse_args()
    root = Path(args.run_root)
    out = root / "web_search"
    out.mkdir(parents=True, exist_ok=True)
    suite = Suite(args.url, str(root))
    port = int(os.environ.get("CDP_PORT", "0"))
    caps = capability_groups(root / "capabilities.json",
                             require=("xtest", "cdp", "images"))
    print(f"WEB_SEARCH_START query={args.query!r} cdp_version="
          f"{bool(version(port))} caps={caps.get('ok')} tools={caps.get('tool_count', 0)}")

    results = []
    for label, url in search_urls(args.query):
        info = suite.browse(url, label=f"search_{label}")
        dom = info.get("dom") or {}
        items = dom.get("items") or []
        tid = str(info.get("target_id", ""))
        dom_tool = call_tool(suite, "browser.dom", {"id": tid}) if tid else {}
        snap = call_tool(suite, "browser.snapshot", {"id": tid}) if tid else {}
        shot = call_tool(suite, "browser.screenshot", {"id": tid}) if tid else {}
        print(f"WEB_SEARCH label={label} requested={url} "
              f"dom_url={dom.get('url', '')!r} title={dom.get('title', '')!r} "
              f"items={len(items)} body_bytes={dom.get('body_bytes', 0)} "
              f"screenshot={info.get('screenshot', {}).get('bytes', 0)} "
              f"error={info.get('error', '')}")
        for item in items[:12]:
            print(f"WEB_ITEM label={label} asin={item.get('asin', '')} "
                  f"title={str(item.get('title', ''))[:120]!r}")
        results.append({"label": label, "requested_url": url, "browse": info,
                        "cdp_dom": dom_tool, "cdp_snapshot": {k: v for k, v in snap.items()
                                                              if k != "elements"},
                        "cdp_snapshot_elements": len(snap.get("elements", []) or []),
                        "cdp_screenshot": shot,
                        "open_tabs": len(page_targets(port))})
    p = out / "results.json"
    p.write_text(json.dumps(scrub({"query": args.query, "results": results}),
                            indent=2, sort_keys=True, default=str) + "\n")
    os.chmod(p, 0o600)

    # A real search result means a live external DOM, not about:blank and not a
    # Chrome error page. Honest negatives are printed, never faked as a pass.
    real = [r for r in results
            if str((r["browse"].get("dom") or {}).get("url", "")).startswith("https://")
            and int((r["browse"].get("dom") or {}).get("body_bytes", 0)) > 0]
    amazon = next((r for r in results if r["label"] == "amazon"), {})
    amazon_items = len((amazon.get("browse", {}).get("dom") or {}).get("items") or [])
    web = next((r for r in results if r["label"] == "web"), {})
    web_body = int((web.get("browse", {}).get("dom") or {}).get("body_bytes", 0))
    ok = bool(real) and (amazon_items > 0 or web_body > 0)
    print(f"AMAZON_ITEMS count={amazon_items} query={args.query!r} "
          f"source={'live_amazon_dom' if amazon_items else 'external_web_or_blocked'}")
    print(f"WEB_RESULT ok={'yes' if ok else 'no'} query={args.query!r} "
          f"real_dom_pages={len(real)} amazon_items={amazon_items} "
          f"web_body_bytes={web_body} results={p}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
