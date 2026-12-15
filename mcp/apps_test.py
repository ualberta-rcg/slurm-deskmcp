#!/usr/bin/env python3
"""v2 app drive: actually launch and USE Chrome and CVMFS software via MCP.

Runs INSIDE the Slurm job against the allocated loopback MCP sidecar with all
capability groups enabled. Every action goes through tools/call so the same
contract other AIs see is the one under test. Hard gates are additive; no v1
gate is loosened. Screen-derived content stays on-cluster (image.content
refuses external calls); only public/non-sensitive task text may reach a model.

    python3 -I -B mcp/apps_test.py --url http://127.0.0.1:$MCP_PORT/mcp \
        --token-file "$TMP/mcp.token" --run-root "$RUN_ROOT"
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PROJECT / "evals"))
from client import MCPClient, scrub  # noqa: E402
from apps_checkers import (capability_groups, observation_ablation,  # noqa: E402
                           png, typed_file)

SENTINEL = "ADESK_FAKE_TOKEN_7f3c91e0b4a"


def payload(text):
    try:
        d = json.loads(text)
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def http_status(url, timeout=10):
    """Status + size only; never dump an external response body."""
    try:
        p = subprocess.run(["curl", "-s", "-o", "/dev/null", "--max-time", str(timeout),
                            "-w", "%{http_code}", url], capture_output=True,
                           text=True, timeout=timeout + 3, check=False)
        return int(p.stdout.strip()) if p.stdout.strip().isdigit() else 0
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


class Suite:
    def __init__(self, url, token_file, run_root):
        self.c = MCPClient(url, run_root=run_root, token_file=token_file or None)
        self.root = Path(run_root)
        self.out = self.root / "apps"
        self.out.mkdir(parents=True, exist_ok=True)
        self.gates = []
        self.step = 0
        self.c.provider, self.c.role, self.c.model = "aleph", "control", "apps-test"

    def call(self, name, args=None):
        self.step += 1
        text, _event = self.c.tools_call(name, args or {}, step=self.step,
                                         model="apps-test", endpoint="apps_test")
        return payload(text)

    def gate(self, name, ok, detail=None, info=False):
        ok = bool(ok)
        entry = {"gate": name, "status": "INFO" if info else ("PASS" if ok else "FAIL"),
                 "detail": scrub(detail or {})}
        self.gates.append(entry)
        text = json.dumps(entry["detail"], sort_keys=True, default=str)[:280]
        print(f"APPS_GATE {name}={entry['status']} {text}")
        return ok

    def save(self, name, obj):
        p = self.out / name
        p.write_text(json.dumps(scrub(obj), indent=2, sort_keys=True,
                                default=str) + "\n")
        os.chmod(p, 0o600)
        return p

    def wait_for(self, fn, attempts=10, interval=1.0):
        """Bounded readiness wait; no tight polling, no sleep loop in a job script."""
        last = None
        for _ in range(attempts):
            last = fn()
            if isinstance(last, dict) and last.get("ok"):
                return last
            time.sleep(interval)
        return last or {"ok": False}

    def run(self):
        hard = []
        self.c.initialize()
        tools = self.c.tools_list()
        self.c.write_tools_snapshot(tools)
        names = {t["name"] for t in tools}
        fixture = int(os.environ.get("DESKMCP_FIXTURE_PORT", "0"))

        # 1. Capability-gated surface: apps ON for this trusted drive, shell OFF.
        caps = capability_groups(self.root / "capabilities.json")
        denied = self.call("run_shell", {"cmd": "echo should-be-denied"})
        required = {"app.launch", "app.state", "browser.navigate", "browser.snapshot",
                    "image.capture", "image.scale", "desktop.type", "desktop.key"}
        hard.append(self.gate("capability_surface",
                             caps.get("ok") and required <= names and
                             denied.get("error") == "TOOL_DENIED",
                             {"caps": caps, "missing": sorted(required - names),
                              "shell": denied.get("error"), "tools": len(names)}))

        # 2. Really type into a real xterm, then check the resulting file.
        # A maximized Chrome owns the screen, so the terminal must first be
        # raised/focused by EWMH id; a hardcoded click coordinates can hit Chrome.
        baseline = self.call("desktop.windows", {})
        before = {w.get("id") for w in baseline.get("windows", [])}
        launched = self.call("app.launch", {"name": "xterm"})
        pid = launched.get("pid", 0)

        def xterm_window():
            state = self.call("app.state", {"pid": pid}) if pid else {}
            new = [w for w in state.get("windows", []) or [] if w.get("id") not in before]
            # xterm's WM_NAME is the shell's "user@host: cwd", not "xterm", so
            # identify the newly mapped terminal by its size and by excluding
            # the already-running Chrome (2986135: new_windows=1, match missed).
            pick = next((w for w in new
                         if (w.get("geometry") or {}).get("w", 0) >= 100 and
                         (w.get("geometry") or {}).get("h", 0) >= 100 and
                         "chrome" not in " ".join(str(t) for t in
                                                  w.get("titles", [])).lower()), None)
            return {"ok": bool(pick), "state": state, "window": pick or {},
                    "new_windows": len(new)}

        observed = self.wait_for(xterm_window, attempts=10, interval=1.0)
        win = observed.get("window") or {}
        self.save("xterm_launch.json", {"launch": launched,
                                        "state": observed.get("state"),
                                        "observed": {"ok": observed.get("ok"),
                                                     "window": win,
                                                     "new_windows": observed.get("new_windows")}})
        activated = {}
        if win.get("id"):
            activated = self.call("desktop.activate", {"id": win["id"]})
            geo = activated.get("geometry") or win.get("geometry") or {}
            x = int(geo.get("x", 40)) + max(int(geo.get("w", 600)) // 2, 10)
            y = int(geo.get("y", 40)) + max(int(geo.get("h", 400)) // 2, 10)
            self.call("desktop.click", {"x": min(x, 1400), "y": min(y, 860)})
            self.call("desktop.type", {"text": "printf adesk-typed > xtyped.txt"})
            self.call("desktop.key", {"key": "Return"})
        check = self.wait_for(lambda: typed_file(self.root), attempts=10, interval=1.0)
        hard.append(self.gate("xterm_typed_file", pid and win.get("id") and check.get("ok"),
                             {"pid": pid, "check": check, "window": win.get("id", ""),
                              "activated": activated.get("ok", False),
                              "new_windows": observed.get("new_windows", 0)}))
        print(f"XTYPED_FILE={'PASS' if check.get('ok') else 'FAIL'} "
              f"pid={pid} bytes={check.get('bytes', 0)} "
              f"observed={check.get('observed', '')!r}")

        # 3. CVMFS gnuplot through MCP + scipy-stack matplotlib from the job.
        plot_launch = self.call("app.launch", {"name": "gnuplot"})
        gnu_png = self.wait_for(lambda: png(self.root / "gnuplot_check.png"),
                                attempts=15, interval=1.0)
        mpl_png = png(self.root / "plot.png")
        self.save("plots.json", {"gnuplot_launch": plot_launch,
                                 "gnuplot_png": gnu_png, "matplotlib_png": mpl_png})
        hard.append(self.gate("cvmfs_plot", plot_launch.get("ok") and
                             gnu_png.get("ok") and mpl_png.get("ok"),
                             {"gnuplot": gnu_png, "matplotlib": mpl_png}))

        # 4. Fixture serves the generated PNG; Chrome displays it for real.
        plot_url = f"http://127.0.0.1:{fixture}/file/plot.png"
        nav = self.call("browser.navigate", {"url": plot_url})
        tid = nav.get("target_id", "")
        shot = self.call("browser.screenshot", {"id": tid})
        dom = self.call("browser.dom", {"id": tid})
        png_status = http_status(plot_url)
        self.save("plot_browse.json", {"navigate": nav, "screenshot": shot, "dom": dom,
                                       "png_status": png_status})
        hard.append(self.gate("plot_chrome_readback",
                             nav.get("ok") and nav.get("url", "").endswith("/file/plot.png")
                             and (shot.get("bytes") or 0) > 0
                             and shot.get("url", "").endswith("/file/plot.png")
                             and dom.get("url", "").endswith("/file/plot.png")
                             and png_status == 200
                             and png(self.root / "plot.png").get("ok"),
                             {"url": nav.get("url", ""), "attempts": nav.get("attempts"),
                              "screenshot_bytes": shot.get("bytes", 0),
                              "screenshot_url": shot.get("url", ""),
                              "dom_url": dom.get("url", ""), "png_status": png_status}))

        # 5. Image perception ladder: capture -> scale -> bounded content block.
        cap = self.call("image.capture", {"source": "screen"})
        scaled = self.call("image.scale", {"path": cap.get("path", ""),
                                           "preset": "xga"}) if cap.get("ok") else {}
        content = self.call("image.content", {"path": scaled.get("path", "")}) \
            if scaled.get("ok") else {}
        perception = (cap.get("ok") and scaled.get("ok") and
                      scaled.get("coordinate_scale", {}).get("x", 0) > 0 and
                      content.get("ok") and content.get("external_provider") is False)
        hard.append(self.gate("plot_perception", perception,
                             {"capture_bytes": cap.get("bytes", 0),
                              "coordinate_scale": scaled.get("coordinate_scale", {}),
                              "content_bytes": content.get("bytes", 0),
                              "external_provider": content.get("external_provider", None)}))
        print(f"PLOT_PERCEPTION={'PASS' if perception else 'FAIL'} "
              f"image_bytes={cap.get('bytes', 0)} "
              f"coordinate_scale={scaled.get('coordinate_scale', {})} "
              f"content_bytes={content.get('bytes', 0)}")

        # 6. DOM snapshot-with-refs + CDP click on the Amazon-shaped mirror.
        mirror_url = f"http://127.0.0.1:{fixture}/amazon"
        mirror_nav = self.call("browser.navigate", {"url": mirror_url})
        mtid = mirror_nav.get("target_id", "")
        snap = self.call("browser.snapshot", {"id": mtid})
        elements = snap.get("elements", []) or []
        items = [e for e in elements if e.get("asin")]
        clicked = self.call("browser.click", {"ref": "e0", "id": mtid,
                                              "snapshot_id": snap.get("snapshot_id", "")}) \
            if elements else {}
        self.save("browse_mirror.json", {"navigate": mirror_nav,
                                        "snapshot": {k: v for k, v in snap.items()
                                                     if k != "elements"},
                                        "items": items[:12], "click": clicked})
        hard.append(self.gate("dom_snapshot_refs", mirror_nav.get("ok") and
                             snap.get("ok") and snap.get("url", "").endswith("/amazon") and
                             len(items) >= 5 and clicked.get("ok"),
                             {"elements": snap.get("element_count", 0),
                              "items": len(items), "snapshot_id": snap.get("snapshot_id", ""),
                              "target_id": mtid, "snapshot_url": snap.get("url", ""),
                              "clicked": clicked.get("clicked", [])}))
        github = http_status("https://github.com/")
        amazon = http_status("https://www.amazon.com/s?k=usb%20cable")
        print(f"BROWSE_RESULT fixture_mirror="
              f"{'yes' if mirror_nav.get('ok') else 'no'} items={len(items)} "
              f"curl_github={github} curl_amazon={amazon} synthetic=yes "
              f"url={mirror_nav.get('url', '')[:120]!r}")
        print(f"AMAZON_ITEMS count={len(items)} synthetic=yes source=loopback_mirror")
        self.gate("external_allowlist_honesty", True,
                  {"github": github, "amazon": amazon,
                   "note": "status-only; Squid allowlist may block Amazon"}, info=True)

        # 7. OSWorld-style observation ablation (a record, never a loosened gate).
        a11y = self.call("desktop.a11y_tree", {})
        som = self.call("image.som", {"path": cap.get("path", ""),
                                      "rects": [{"x": e.get("x", 0), "y": e.get("y", 0),
                                                 "w": e.get("w", 40), "h": e.get("h", 20)}
                                                for e in elements[:8]]}) \
            if cap.get("ok") else {}
        ablation = observation_ablation([
            {"observation_type": "screenshot", "bytes": cap.get("bytes", 0),
             "sha256": str(cap.get("sha256", ""))[:16]},
            {"observation_type": "a11y_tree", "text_bytes": a11y.get("text_bytes", 0),
             "elements": len(a11y.get("elements", []) or [])},
            {"observation_type": "screenshot_a11y_tree",
             "bytes": cap.get("bytes", 0), "elements": len(a11y.get("elements", []) or [])},
            {"observation_type": "som", "marks": som.get("marks", 0),
             "enabled": som.get("ok", False)},
        ], self.out / "ablation.json")
        self.gate("observation_ablation_record", ablation.get("ok"),
                  {"rows": ablation.get("rows"), "som": som.get("ok", False)}, info=True)

        # 8. Router redaction + peer-visible contract.
        report = self.call("router.report", {})
        report_text = json.dumps(report)
        hard.append(self.gate("router_redacted", report.get("ok") is not False and
                             "Authorization" not in report_text and
                             SENTINEL not in report_text and
                             report.get("frontier") is None,
                             {"roles": len(report.get("roles", [])),
                              "providers": len(report.get("providers", []))}))

        ok = sum(1 for g in self.gates if g["status"] == "PASS")
        expected = len(hard)
        failed = [g["gate"] for g in self.gates if g["status"] == "FAIL"]
        self.save("apps_gates.json", {"gates": self.gates, "ok": ok,
                                     "expected": expected, "failed": failed})
        print(f"APPS_TEST_RESULT ok={ok}/{expected} failed={','.join(failed) or 'none'} "
              f"steps={self.step}")
        return 0 if all(hard) else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("DESKMCP_MCP_URL", ""))
    ap.add_argument("--token-file", default=os.environ.get("DESKMCP_MCP_TOKEN_FILE", ""))
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    args = ap.parse_args()
    if not args.url:
        print("APPS_TEST_RESULT ok=0/0 failed=no_url")
        return 1
    return Suite(args.url, args.token_file, args.run_root).run()


if __name__ == "__main__":
    sys.exit(main())
