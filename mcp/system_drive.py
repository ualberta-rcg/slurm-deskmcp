#!/usr/bin/env python3
"""In-job thorough deskmcp system drive: additive app/browser/fixture gates.

Runs INSIDE jobs/system_drive.sbatch after the allocated desktop, Chrome/CDP,
fixture and MCP stack are up. Every observation goes through the public MCP
`tools/call` contract; the 8 deterministic fixtures are validated with the
existing programmatic `evals/checkers.py:check()`. Nothing here loosens a gate
or duplicates a ranker/checker. Standard library only.

    python3 -I -B mcp/system_drive.py --url http://127.0.0.1:$MCP_PORT/mcp \
        --token-file "$TMP/mcp.token" --run-root "$RUN_ROOT" \
        --fixture-port "$DESKMCP_FIXTURE_PORT"
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PROJECT / "evals"))
from cdp import page_targets, version  # noqa: E402
from client import MCPClient, scrub  # noqa: E402
from checkers import check  # noqa: E402
from apps_checkers import capability_groups  # noqa: E402


def payload(text):
    try:
        d = json.loads(text)
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {"error": "UNPARSEABLE", "raw": text[:300]}


class Suite:
    def __init__(self, url, token_file, run_root, fixture_port):
        self.c = MCPClient(url, run_root=run_root, token_file=token_file)
        self.root = Path(run_root)
        self.out = self.root / "system_drive"
        self.out.mkdir(parents=True, exist_ok=True)
        self.fixture = fixture_port
        self.gates = []
        self.step = 0

    def call(self, name, args=None):
        self.step += 1
        text, _event = self.c.tools_call(name, args or {}, step=self.step,
                                         model="", endpoint="system_drive")
        return payload(text)

    def gate(self, name, ok, detail=None, info=False):
        status = "INFO" if info else ("PASS" if ok else "FAIL")
        entry = {"gate": name, "status": status, "detail": scrub(detail or {})}
        self.gates.append(entry)
        text = json.dumps(entry["detail"], sort_keys=True, default=str)[:280]
        print(f"SYSTEM_GATE {name}={status} {text}")
        return ok

    def save(self, name, obj):
        p = self.out / name
        p.write_text(json.dumps(scrub(obj), indent=2, sort_keys=True, default=str) + "\n")
        os.chmod(p, 0o600)
        return p

    def capability_surface(self):
        tools = self.c.tools_list()
        caps = capability_groups(self.root / "capabilities.json")
        self.gate("capability_surface", len(tools) >= 41 and caps.get("ok") is True,
                  {"tools": len(tools), "groups": caps.get("enabled_groups", []),
                   "missing": caps.get("missing", []), "apps_listed": caps.get("apps_listed")})

    def app_sweep(self):
        """Launch + observe MORE of the allowlist than apps_test.py's two apps."""
        listing = self.call("app.list", {})
        available = {a.get("name") for a in listing.get("apps", []) if a.get("available")}
        # chrome is deliberately skipped: the job already runs a CDP-attached
        # Chrome and app.launch's fixed argv would spawn a second instance.
        names = [n for n in ("xfce4-terminal", "import", "ffmpeg", "gnuplot", "xterm")
                 if n in available]
        launched = []
        for name in names:
            launch = self.call("app.launch", {"name": name})
            pid = launch.get("pid", 0)
            state = self.call("app.state", {"pid": pid}) if pid else {}
            alive = any(p.get("alive") for p in state.get("processes", []) or [])
            launched.append({"name": name, "ok": bool(launch.get("ok")),
                             "pid": pid, "alive": alive})
        state_file = self.root / "apps.json"
        try:
            tracked = len(json.loads(state_file.read_text()).get("launched", []))
        except (OSError, ValueError):
            tracked = 0
        self.save("app_sweep.json", {"available": sorted(available),
                                    "launched": launched, "tracked": tracked})
        ok = len(names) >= 3 and all(x["ok"] and x["alive"] for x in launched) and \
            tracked >= len(names)
        print(f"APP_SWEEP_GATE={'PASS' if ok else 'FAIL'} apps={len(launched)} "
              f"tracked={tracked} skipped=chrome(cdp_instance_running)")
        self.gate("app_sweep", ok, {"apps": len(launched), "tracked": tracked,
                                    "names": [x["name"] for x in launched]})

    def browser_sweep(self):
        """Two live CDP tabs: snapshot refs/click vs screenshot/DOM agreement."""
        mirror = f"http://127.0.0.1:{self.fixture}/amazon"
        plot = f"http://127.0.0.1:{self.fixture}/file/plot.png"
        port = int(os.environ.get("CDP_PORT", "0"))
        nav1 = self.call("browser.navigate", {"url": mirror})
        nav2 = self.call("browser.navigate", {"url": plot})
        tid1, tid2 = nav1.get("target_id", ""), nav2.get("target_id", "")
        snap = self.call("browser.snapshot", {"id": tid1})
        elements = snap.get("elements", []) or []
        items = [e for e in elements if e.get("asin")]
        clicked = self.call("browser.click", {"ref": "e0", "id": tid1,
                                             "snapshot_id": snap.get("snapshot_id", "")}) \
            if elements else {}
        shot = self.call("browser.screenshot", {"id": tid2})
        dom = self.call("browser.dom", {"id": tid2})
        targets = [t.get("id") for t in page_targets(port)]
        cdp_version = version(port)
        self.save("browser_sweep.json", {"nav1": nav1, "nav2": nav2,
                                        "snapshot": {k: v for k, v in snap.items()
                                                     if k != "elements"},
                                        "items": items[:12], "click": clicked,
                                        "screenshot": shot, "dom": dom,
                                        "targets": targets})
        ok = (nav1.get("ok") and nav2.get("ok") and snap.get("ok") and
              len(items) >= 5 and clicked.get("ok") and shot.get("ok") and
              shot.get("bytes", 0) > 0 and
              str(shot.get("url", "")).endswith("/file/plot.png") and
              str(dom.get("url", "")) == str(shot.get("url", "")) and
              tid1 in targets and tid2 in targets and len(targets) >= 2 and
              bool(cdp_version))
        print(f"CDP_MULTITAB_GATE={'PASS' if ok else 'FAIL'} tabs={len(targets)} "
              f"items={len(items)} screenshot_bytes={shot.get('bytes', 0)} "
              f"screenshot_url={shot.get('url', '')!r}")
        self.gate("browser_sweep", ok,
                  {"tabs": len(targets), "items": len(items),
                   "screenshot_bytes": shot.get("bytes", 0),
                   "screenshot_url": shot.get("url", ""), "dom_url": dom.get("url", ""),
                   "cdp_version_present": bool(cdp_version)})
        closed = self.call("browser.close", {"id": tid2})
        self.gate("cdp_target_lifecycle", closed.get("closed") == tid2,
                  {"closed": closed.get("closed", ""), "expected": tid2})

    def _fixture_server(self, run_dir):
        """Fresh fixture server per task on the SAME claimed loopback port.

        `browser.fixture_action` in mcp/server.py talks to $DESKMCP_FIXTURE_PORT,
        so the MCP tool ladder still drives every action. A shared server would
        accumulate `reset_count` across tasks and break `state_clean` (3040021).
        """
        return subprocess.Popen(
            [sys.executable, "-I", str(PROJECT / "evals" / "fixtures" / "server.py"),
             "--port", str(self.fixture), "--run-dir", str(run_dir)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _wait_ready(self, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(
                        f"http://127.0.0.1:{self.fixture}/health", timeout=1):
                    return True
            except (OSError, urllib.error.HTTPError):
                time.sleep(0.2)
        return False

    def fixture_ladder(self):
        """Drive the 8 deterministic fixtures through MCP tools, not raw urllib."""
        # The job's shared fixture server is done with by now (earlier suites ran
        # first); retire it so each task gets an isolated state file.
        pid = os.environ.get("DESKMCP_FIXTURE_PID", "")
        if pid.isdigit():
            try:
                os.kill(int(pid), signal.SIGTERM)
            except OSError:
                pass
            time.sleep(0.3)
        tasks = sorted((PROJECT / "evals" / "tasks").glob("*.json"))
        results = []
        for path in tasks:
            task = json.loads(path.read_text())
            td = self.out / "fixtures" / task.get("id", "unknown")
            td.mkdir(parents=True, exist_ok=True)
            proc = self._fixture_server(td)
            try:
                if not self._wait_ready():
                    results.append({"id": task.get("id"), "passed": False,
                                    "reason": "fixture server failed to start"})
                    continue
                for action in task.get("setup", []):
                    self.call("browser.fixture_action",
                              {"kind": action.get("kind", ""),
                               "target": str(action.get("target", "")),
                               "value": str(action.get("value", ""))})
                state = self.call("browser.fixture_get", {})
                try:
                    with urllib.request.urlopen(
                            f"http://127.0.0.1:{self.fixture}/", timeout=5) as r:
                        (td / "page.html").write_bytes(r.read())
                except OSError:
                    pass
                result = check(task, td)
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            results.append(result)
            self.save(f"fixture_{task.get('id', 'unknown')}.json",
                      {"task": task.get("id"), "state": state, "result": result})
            print(f"FIXTURE_LADDER_ITEM id={result['id']} "
                  f"passed={'yes' if result['passed'] else 'no'} reason={result['reason']}")
        ok = sum(1 for r in results if r["passed"])
        self.save("fixture_ladder.json", {"results": results})
        print(f"FIXTURE_LADDER_RESULT ok={ok}/{len(results)}")
        self.gate("fixture_mcp_ladder", bool(results) and ok == len(results),
                  {"passed": ok, "total": len(results), "steps": self.step})

    def run(self):
        self.capability_surface()
        self.app_sweep()
        self.browser_sweep()
        self.fixture_ladder()
        hard = [g for g in self.gates if g["status"] != "INFO"]
        ok = sum(1 for g in hard if g["status"] == "PASS")
        failed = [g["gate"] for g in hard if g["status"] == "FAIL"]
        self.save("gates.json", {"gates": self.gates, "ok": ok,
                                 "expected": len(hard), "failed": failed})
        print(f"SYSTEM_DRIVE_RESULT ok={ok}/{len(hard)} "
              f"failed={','.join(failed) or 'none'} steps={self.step}")
        return 0 if ok == len(hard) else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--token-file", default=os.environ.get("DESKMCP_MCP_TOKEN_FILE", ""))
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    ap.add_argument("--fixture-port", default=os.environ.get("DESKMCP_FIXTURE_PORT", "0"))
    args = ap.parse_args()
    return Suite(args.url, args.token_file, args.run_root, args.fixture_port).run()


if __name__ == "__main__":
    sys.exit(main())
