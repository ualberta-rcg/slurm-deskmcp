#!/usr/bin/env python3
"""Write capabilities.json (0600) and print a doctor-style readiness report.

    python3 -I -B mcp/capabilities.py --run-root "$RUN_ROOT"
    python3 -I -B mcp/capabilities.py --doctor

Outside a live desktop, groups whose readiness probe fails are simply absent
from tools/list; this never lists-and-refuses a disabled tool (ood-api rule).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import registry  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    ap.add_argument("--doctor", action="store_true")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    doc = registry.write_capabilities(args.run_root)
    out = Path(args.out) if args.out else Path(args.run_root) / "capabilities.json"
    report = registry.doctor()
    print(json.dumps(report, sort_keys=True))
    print(f"CAPABILITIES_RESULT groups={','.join(report['enabled_groups'])} "
          f"tools={report['tool_count']} unknown={len(report['unknown_capability_names'])} "
          f"out={out}")
    return 0 if report["ready"] and doc["tool_count"] else 1


if __name__ == "__main__":
    sys.exit(main())
