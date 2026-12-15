#!/usr/bin/env python3
"""In-job child-process env wrapper for the Z.ai/GLM token.

Reads ~/.claude/settings.json.zai.max ONLY inside a Slurm job, then execs the
requested child with ANTHROPIC_AUTH_TOKEN in its environment. The token never
enters a shell variable, argv, a log, or a file. Standard library only.

    python3 -I -B jobs/zai_child.py <child command...>   # via jobs/env.sh
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import provider_probe  # noqa: E402  (same-dir in-job import)


def main():
    argv = sys.argv[1:]
    if not argv:
        print("ZAI_CHILD=FAIL reason=NoChild")
        return 1
    try:
        doc = json.loads(provider_probe.SETTINGS.read_text())
        secret = str((doc.get("env") or {}).get("ANTHROPIC_AUTH_TOKEN", ""))
        if not secret:
            print("ZAI_CHILD=FAIL reason=MissingTokenField")
            return 1
        facts = provider_probe.safe_facts(doc)
        model = provider_probe.model_from_facts(facts)
        if not model:
            print("ZAI_CHILD=FAIL reason=MissingModelFact")
            return 1
        if not provider_probe.redaction_self_test(facts, secret):
            print("ZAI_CHILD=FAIL reason=RedactionLeak")
            return 1
        child_env = dict(os.environ)
        child_env["ANTHROPIC_AUTH_TOKEN"] = secret
        child_env["DESKMCP_EXTERNAL_CALLS"] = "1"
        child_env["DESKMCP_PROVIDER_ZAI_EGRESS_VERIFIED"] = "1"
        child_env["DESKMCP_PROVIDER_ZAI_MODEL"] = model
        child_env.pop("DESKMCP_ALWAYS_UP_ONLY", None)
        # Never inject ANTHROPIC_BASE_URL: its /api/anthropic path is already
        # in the probe-decided chat_path and would be duplicated by the adapter.
        child_env.pop("ANTHROPIC_BASE_URL", None)
        os.execvpe(argv[0], argv, child_env)
    except Exception as exc:  # noqa: BLE001 - type name only, no repr/traceback/headers
        print(f"ZAI_CHILD=FAIL reason={type(exc).__name__}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
