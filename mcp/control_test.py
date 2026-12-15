#!/usr/bin/env python3
"""In-job acceptance for the v2 control layer (additive hard gates).

Runs against the allocated loopback MCP sidecar with a real Xvfb display:
capability gating, ctypes XTEST input, ImageMagick capture/scale/content,
denied/unknown tools, and semconv event attribution. Prints CONTROL_RESULT;

    python3 -I -B mcp/control_test.py --url http://127.0.0.1:$MCP_PORT/mcp \
        --token-file "$TMP/mcp.token" --run-root "$RUN_ROOT"
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from client import MCPClient  # noqa: E402


SEMCONV = ("mcp.method.name", "gen_ai.execute_tool.name", "gen_ai.tool.call.id",
           "gen_ai.client.token.usage", "gen_ai.provider.name", "gen_ai.agent.role")


def payload(text):
    try:
        d = json.loads(text)
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("DESKMCP_MCP_URL", ""))
    ap.add_argument("--token-file", default=os.environ.get("DESKMCP_MCP_TOKEN_FILE", ""))
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    args = ap.parse_args()
    if not args.url:
        print("CONTROL_RESULT ok=0/0 failed=no_url")
        return 1
    root = Path(args.run_root)
    c = MCPClient(args.url, run_root=root, token_file=args.token_file or None)
    c.initialize()
    tools = c.tools_list()
    c.write_tools_snapshot(tools)
    names = {t["name"] for t in tools}
    by_name = {t["name"]: t for t in tools}
    c.provider, c.role, c.model = "aleph", "control", "control-probe"
    gates = {}

    # 1. Capability gating: absent, not listed-and-refused; annotations present.
    caps = payload((root / "capabilities.json").read_text()) \
        if (root / "capabilities.json").is_file() else {}
    gates["REGISTRY_GATE"] = ("app.launch" not in names and
                              "apps" in caps.get("disabled_groups", []) and
                              "desktop.click" in names and
                              "v2 XTEST/AT-SPI backend" in
                              by_name.get("desktop.click", {}).get("description", "") and
                              "annotations" in by_name.get("desktop.geometry", {}) and
                              caps.get("tool_count") == len(tools))

    # 2. Real ctypes XTEST input on the allocated Xvfb display.
    geo = payload(c.tools_call("desktop.geometry", {}, step=1)[0])
    active = payload(c.tools_call("desktop.activate",
                                  {"id": hex(geo.get("root", 0))}, step=21)[0])
    gates["XTEST_GATE"] = all([
        geo.get("ok") and geo.get("width", 0) > 0,
        active.get("ok") and active.get("geometry", {}).get("w", 0) > 0,
        payload(c.tools_call("desktop.move", {"x": 10, "y": 10}, step=2)[0]).get("ok"),
        payload(c.tools_call("desktop.click", {"x": 10, "y": 10}, step=3)[0]).get("ok"),
        payload(c.tools_call("desktop.type", {"text": "echo adesk"}, step=4)[0]).get("ok"),
        payload(c.tools_call("desktop.key", {"key": "ctrl+a"}, step=5)[0]).get("ok"),
        payload(c.tools_call("desktop.scroll", {"amount": 1}, step=6)[0]).get("ok"),
    ])

    # 3. Screen image with coordinates, scaling and an on-cluster content block.
    cap = payload(c.tools_call("image.capture", {"source": "screen"}, step=7)[0])
    scale = payload(c.tools_call("image.scale", {"path": cap.get("path", ""),
                                                 "preset": "xga"}, step=8)[0]) \
        if cap.get("ok") else {}
    content = payload(c.tools_call("image.content", {"path": cap.get("path", "")},
                                   step=9)[0]) if cap.get("ok") else {}
    gates["IMAGES_GATE"] = bool(cap.get("ok") and cap.get("bytes", 0) > 0 and
                                cap.get("sha256") and cap.get("width", 0) > 0 and
                                scale.get("ok") and scale.get("coordinate_scale") and
                                scale.get("map_to_original") and
                                content.get("ok") and
                                content.get("external_provider") is False)

    # 4. Denied and unknown tools stay closed through the shared registry.
    denied = payload(c.tools_call("desktop.shell", {}, step=10)[0])
    unknown = payload(c.tools_call("app.launch", {"name": "xterm"}, step=11)[0])
    gates["CLOSED_TOOLS_GATE"] = (denied.get("error") == "TOOL_DENIED" and
                                  unknown.get("error") == "TOOL_UNKNOWN")

    # 5. semconv attribution on the append-only event stream.
    events = [json.loads(line) for line in (root / "events.jsonl").read_text().splitlines()
              if line.strip()] if (root / "events.jsonl").is_file() else []
    own = [e for e in events if e.get("gen_ai.agent.role") == "control"]
    gates["SEMCONV_GATE"] = bool(own and all(all(k in e for k in SEMCONV) for e in own)
                                 and all(e.get("mcp.method.name") == "tools/call"
                                         for e in own))

    # 6. AT-SPI tree only if its doctor passed (fail-closed, never fail-open).
    if "desktop.a11y_tree" in names:
        tree = payload(c.tools_call("desktop.a11y_tree", {}, step=12)[0])
        gates["A11Y_GATE"] = bool(tree.get("snapshot_id") and
                                  "text_bytes" in tree and "elements" in tree)
    else:
        print("CONTROL_NOTE a11y=unavailable doctor_failed=fail_closed")

    ok, failed = sum(gates.values()), [k for k, v in gates.items() if not v]
    for k, v in gates.items():
        print(f"CONTROL_GATE {k}={'PASS' if v else 'FAIL'}")
    if not gates["IMAGES_GATE"]:
        # A failed gate needs a diagnosis in the retained log, not just a red X.
        for label, doc in (("capture", cap), ("scale", scale), ("content", content)):
            print(f"CONTROL_DETAIL image_{label}="
                  f"{json.dumps(doc, sort_keys=True, default=str)[:600]}")
    print(f"CONTROL_RESULT ok={ok}/{len(gates)} failed={','.join(failed) or 'none'} "
          f"tools={len(tools)} events={len(events)} semconv_events={len(own)} "
          f"geometry={geo.get('width', 0)}x{geo.get('height', 0)} "
          f"image_bytes={cap.get('bytes', 0)}")
    return 0 if ok == len(gates) else 1


if __name__ == "__main__":
    sys.exit(main())
