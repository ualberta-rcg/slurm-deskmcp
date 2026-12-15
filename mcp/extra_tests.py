#!/usr/bin/env python3
"""Extra acceptance tests for the v1 agent desktop, incl. a real web browse.

Runs INSIDE the Slurm job after the XFCE/Chrome/MCP stack is up. Uses the same
public MCP tools/call contract an agent would use, plus CDP readback of the
live headful browser. Page text from the open web is untrusted DATA: bounded,
scrubbed, hashed and recorded -- never executed, never sent to a model.

    python3 -I mcp/extra_tests.py --url http://127.0.0.1:$MCP_PORT/mcp \
        --run-root "$RUN_ROOT"
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cdp import CDP, CDPError, page_targets, version  # noqa: E402
from client import MCPClient, hash_observation, scrub  # noqa: E402

# Key-shaped FAKE sentinel, never a real credential. Must not reach any artifact.
SENTINEL = "sk-ADESKFAKESENTINEL0123456789"
HOSTS = (
    "https://www.amazon.com/",
    "https://www.amazon.ca/",
    "https://www.amazon.com/s?k=usb%20cable",
    "https://github.com/",
    "https://docs-api.vulcan.alliancecan.ca/",
    "https://example.com/",
)
BROWSE_URLS = (
    "https://www.amazon.com/s?k=usb%20cable",
    "https://www.amazon.ca/s?k=usb%20cable",
    "https://www.amazon.com/",
)
# v1's 18-tool contract must remain a SUBSET of the v2 capability-gated list;
# v2 may add tools, never drop one of these. Additive, not a loosened gate.
V1_TOOLS = frozenset({
    "browser.list_targets", "browser.open", "browser.activate", "browser.close",
    "browser.fixture_get", "browser.fixture_action", "desktop.screenshot",
    "desktop.windows", "desktop.a11y_tree", "desktop.click", "desktop.type",
    "desktop.key", "desktop.scroll", "slurm.job_status", "slurm.queue_status",
    "router.list_capabilities", "router.select", "alliance_docs_query",
})
PAGE_EXPR = r"""(() => {
  const pick = (e) => (e.innerText || e.textContent || '').trim().replace(/\s+/g, ' ');
  const cards = Array.from(document.querySelectorAll(
    '[data-component-type="s-search-result"], [data-asin]'));
  const items = [];
  for (const el of cards) {
    const h = el.querySelector('h2, h3, .a-size-base-plus, .a-size-medium');
    const title = h ? pick(h) : '';
    const asin = el.getAttribute('data-asin') || '';
    if (title && !items.some(i => i.title === title))
      items.push({title: title.slice(0, 180), asin: asin.slice(0, 32)});
    if (items.length >= 12) break;
  }
  return {title: (document.title || '').slice(0, 200),
          url: (location.href || '').slice(0, 300),
          ready_state: document.readyState,
          body_bytes: (document.body ? document.body.innerText.length : 0),
          body_head: (document.body ? document.body.innerText : '').slice(0, 400),
          items: items,
          headings: Array.from(document.querySelectorAll('h1,h2'))
                     .map(pick).filter(Boolean).slice(0, 8)};
})()"""


def http_status(url, timeout=12):
    """Status + size only; never dump external response bodies."""
    try:
        p = subprocess.run(["curl", "-s", "-o", "/dev/null", "--max-time", str(timeout),
                            "-w", "%{http_code} %{size_download}", url],
                           capture_output=True, text=True, timeout=timeout + 3, check=False)
        code, _, size = p.stdout.strip().partition(" ")
        return {"status": int(code) if code.isdigit() else 0, "bytes": int(size or 0)}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"status": 0, "bytes": 0}


class Suite:
    def __init__(self, url, run_root):
        self.c = MCPClient(url, run_root=run_root,
                           token_file=os.environ.get("DESKMCP_MCP_TOKEN_FILE", ""))
        self.out = Path(run_root) / "extra"
        self.out.mkdir(parents=True, exist_ok=True)
        self.results = []
        self.step = 0
        self.cdp_port = int(os.environ.get("CDP_PORT", "0"))

    def call(self, name, args=None):
        self.step += 1
        text, event = self.c.tools_call(name, args or {}, step=self.step,
                                        model="", endpoint="extra_tests")
        try:
            return json.loads(text), event
        except ValueError:
            return {"error": "UNPARSEABLE", "raw": text[:300]}, event

    def check(self, name, ok, detail=None, info=False):
        status = "INFO" if info else ("PASS" if ok else "FAIL")
        entry = {"test": name, "status": status, "detail": scrub(detail or {})}
        self.results.append(entry)
        text = json.dumps(entry["detail"], sort_keys=True, default=str)[:280]
        print(f"EXTRA_TEST {name}={status} {text}")
        return ok

    def save(self, name, obj):
        path = self.out / name
        path.write_text(json.dumps(scrub(obj), indent=2, sort_keys=True, default=str) + "\n")
        os.chmod(path, 0o600)
        return path

    def x(self, name, args=None):
        return subprocess.run([name] + (args or []), capture_output=True,
                              text=True, timeout=20, check=False).stdout.strip()

    def browse(self, url, label="browse"):
        """Open the URL through MCP, then read the live CDP page DOM."""
        opened, _ = self.call("browser.open", {"url": url})
        target = opened.get("target", {}) if isinstance(opened, dict) else {}
        tid = str(target.get("id", ""))
        info = {"requested_url": url, "target_id": tid, "open": opened}
        if not tid:
            info["error"] = "CDP /json/new did not return a target id"
            return info
        # Activate the tab through the MCP tool before touching its renderer.
        activated, _ = self.call("browser.activate", {"id": tid})
        info["activated"] = activated.get("activated", "")
        ws_url, page = "", {}
        for _ in range(20):                      # bounded wait, no tight poll
            pages = [t for t in page_targets(self.cdp_port) if t.get("type") == "page"]
            page = next((t for t in pages if t.get("id") == tid), {})
            ws_url = page.get("webSocketDebuggerUrl", "")
            if ws_url and (page.get("title") or page.get("url", "").startswith("chrome-error")):
                break
            time.sleep(1)
        info["cdp_target"] = {"title": page.get("title", ""), "url": page.get("url", ""),
                              "ws": bool(ws_url)}
        if not ws_url:
            info["error"] = "no CDP WebSocket for the new page"
            return info
        try:
            cdp = CDP(ws_url, timeout=10)
        except (CDPError, OSError, ValueError) as exc:
            info["error"] = f"CDP handshake: {type(exc).__name__}"
            return info
        try:
            # A freshly created target first exposes its initial about:blank
            # document; poll Runtime.evaluate until navigation commits. Retries
            # are per-attempt so a slow renderer cannot abort the whole browse.
            dom, attempts, errors = {}, 0, 0
            for attempts in range(1, 26):
                try:
                    dom = cdp.evaluate(PAGE_EXPR, timeout=5) or {}
                except (CDPError, OSError, ValueError):
                    errors += 1
                    dom = {}
                    time.sleep(1)
                    continue
                cur = str(dom.get("url", ""))
                if cur and cur != "about:blank" and (dom.get("body_bytes") or
                                                     dom.get("title")):
                    break
                time.sleep(1)
            info.update({"read_attempts": attempts, "read_errors": errors,
                         "dom": scrub(dom)})
            # 16 hex chars: enough as a run-local fingerprint, short of the
            # scrubber's key-shaped 40+ hex pattern.
            info["dom_sha256"] = hash_observation(json.dumps(dom, sort_keys=True,
                                                             default=str))[:16]
            try:
                shot = cdp.call("Page.captureScreenshot",
                                {"format": "png", "captureBeyondViewport": False},
                                timeout=12)
                raw = base64.b64decode(shot.get("data", ""), validate=True)
                if raw[:8] == b"\x89PNG\r\n\x1a\n":
                    png = self.out / f"{label}.png"
                    png.write_bytes(raw)
                    os.chmod(png, 0o600)
                    info["screenshot"] = {"path": str(png), "bytes": len(raw),
                                          "sha256": hashlib.sha256(raw).hexdigest()[:16]}
            except (CDPError, ValueError, OSError) as exc:
                info["screenshot_error"] = type(exc).__name__
        finally:
            cdp.close()
        return info

    def run(self):
        hard = []

        # --- X / CDP infrastructure -------------------------------------------
        dims = self.x("xdpyinfo", ["-display", os.environ.get("DISPLAY", "")])
        hard.append(self.check("x_display", "1440x900" in dims,
                               {"dimensions": next((l.strip() for l in dims.splitlines()
                                                    if "dimensions" in l), "")}))
        wm = self.x("xprop", ["-root", "_NET_SUPPORTING_WM_CHECK"])
        hard.append(self.check("ewmh_window_manager", "window id" in wm, {"xprop": wm[:120]}))
        try:
            v = version(self.cdp_port)
        except OSError:
            v = {}
        hard.append(self.check("cdp_version", bool(v.get("Browser")),
                               {"browser": v.get("Browser", ""),
                                "protocol": v.get("Protocol-Version", "")}))
        try:
            targets = page_targets(self.cdp_port)
        except OSError:
            targets = []
        self.save("targets.json", {"targets": targets})
        hard.append(self.check("cdp_page_target", any(t.get("type") == "page" for t in targets),
                               {"targets": len(targets)}))

        # --- MCP contract ------------------------------------------------------
        reply = self.c.initialize()
        proto = reply.get("result", {}).get("protocolVersion", "")
        hard.append(self.check("mcp_protocol", proto == "2025-06-18", {"version": proto}))
        tools = self.c.tools_list()
        names = [t["name"] for t in tools]
        self.c.write_tools_snapshot(tools)
        hard.append(self.check("mcp_tools_list", len(names) >= 18 and
                               V1_TOOLS <= set(names) and
                               all("." in n or n == "alliance_docs_query" for n in names),
                               {"count": len(names),
                                "missing_v1": sorted(V1_TOOLS - set(names))}))
        denied, _ = self.call("run_shell", {"cmd": "echo should-be-denied"})
        hard.append(self.check("mcp_shell_denied", denied.get("error") == "TOOL_DENIED",
                               {"error": denied.get("error")}))
        unknown, _ = self.call("browser.not_a_tool", {})
        hard.append(self.check("mcp_unknown_tool", unknown.get("error") == "TOOL_UNKNOWN",
                               {"error": unknown.get("error")}))

        # --- connector / DOM ladder (no raw pixels) ---------------------------
        self.call("browser.fixture_action", {"kind": "reset"})
        self.call("browser.fixture_action", {"kind": "type", "target": "name", "value": "adesk"})
        self.call("browser.fixture_action", {"kind": "submit", "target": "go", "value": "adesk"})
        state, _ = self.call("browser.fixture_get", {})
        hard.append(self.check("mcp_connector_readback", "adesk" in json.dumps(state),
                               {"state_keys": sorted(state) if isinstance(state, dict) else []}))
        shot, _ = self.call("desktop.screenshot", {})
        hard.append(self.check("mcp_x_screenshot", (shot.get("bytes") or 0) > 0,
                               {"bytes": shot.get("bytes")}))
        windows, _ = self.call("desktop.windows", {})
        self.check("mcp_window_ladder", bool(windows),
                   {"error": windows.get("error", ""), "stdout": str(windows.get("stdout", ""))[:120]},
                   info=True)
        # 2983253: a GNOME keyring modal blocked Chrome's renderer. EWMH titles
        # + the real AT-SPI tree must show no modal; the real DOM gate below
        # proves the renderer actually loaded (never about:blank).
        a11y, _ = self.call("desktop.a11y_tree", {})
        blob = json.dumps({"windows": windows, "a11y": a11y}, default=str)[:8000].lower()
        markers = ("keyring", "unlock login", "authentication required", "enter password")
        found = [m for m in markers if m in blob]
        keyring_absent = not found
        hard.append(self.check("keyring_modal_absent", keyring_absent,
                               {"markers_found": found,
                                "a11y_ok": bool(a11y.get("ok", False))}))
        status, _ = self.call("slurm.job_status", {"job_id": os.environ.get("SLURM_JOB_ID", "")})
        # Slurm reports array tasks under <array_job>_<task>, even when sacct is
        # asked for the per-task SLURM_JOB_ID (2986305: -j 2986310 -> 2986305_0).
        # Require a clean command and one real accounting identity; no substring
        # free-for-all. 2986305_1..7 wrongly failed this gate in the array drive.
        array_job = os.environ.get("SLURM_ARRAY_JOB_ID", "")
        task = os.environ.get("SLURM_ARRAY_TASK_ID", "")
        expected = [j for j in (os.environ.get("SLURM_JOB_ID", ""),
                               f"{array_job}_{task}" if array_job and task else "") if j]
        stdout = str(status.get("stdout", ""))
        hard.append(self.check("mcp_slurm_status",
                               status.get("returncode") == 0 and
                               any(j in stdout for j in expected),
                               {"returncode": status.get("returncode"),
                                "expected_ids": expected}))
        caps, _ = self.call("router.list_capabilities", {})
        self.check("mcp_router_catalog", caps.get("model_count", 0),
                   {"model_count": caps.get("model_count", 0),
                    "capabilities": sorted(caps.get("capabilities", {}))}, info=True)
        docs, _ = self.call("alliance_docs_query",
                            {"question": "How do I request a GPU with sbatch?", "top_n": 1})
        hard.append(self.check("mcp_alliance_docs", docs.get("ok") is not False and
                               bool(docs.get("answer")), {"error": docs.get("error", "")}))

        # --- CDP target lifecycle through MCP ---------------------------------
        blank, _ = self.call("browser.open", {"url": "about:blank"})
        bid = str(blank.get("target", {}).get("id", ""))
        activated, _ = self.call("browser.activate", {"id": bid})
        closed, _ = self.call("browser.close", {"id": bid})
        after = [t.get("id") for t in page_targets(self.cdp_port)]
        hard.append(self.check("cdp_lifecycle", bool(bid) and bid not in after and
                               activated.get("activated") == bid and
                               closed.get("closed") == bid,
                               {"target_id": bid, "closed": closed.get("closed")}))

        # --- external allowlist, status codes only ----------------------------
        statuses = {u: http_status(u) for u in HOSTS}
        self.save("http_statuses.json", statuses)
        reachable = [u for u, s in statuses.items() if s["status"] and s["status"] < 400]
        self.check("external_allowlist", bool(reachable),
                   {"statuses": {urllib.parse.urlparse(u).netloc: s["status"]
                                 for u, s in statuses.items()}}, info=True)
        browse_url = next((u for u in BROWSE_URLS if u in reachable), BROWSE_URLS[0])

        # --- real headful browse + item extraction ----------------------------
        info = self.browse(browse_url)
        self.save("browse.json", info)
        dom = info.get("dom", {}) or {}
        items = dom.get("items", []) or []
        loaded = (bool(dom.get("url")) and dom.get("url") != "about:blank"
                  and not info.get("error"))
        hard.append(self.check("headful_browse_cdp_readback", loaded,
                               {"url": dom.get("url", ""), "title": dom.get("title", ""),
                                "attempts": info.get("read_attempts", 0),
                                "error": info.get("error", "")}))
        hard.append(self.check("keyring_fix_real_dom", keyring_absent and loaded,
                               {"modal_absent": keyring_absent, "real_dom": loaded}))
        print(f"KEYRING_FIX={'PASS' if keyring_absent and loaded else 'FAIL'} "
              f"modal_absent={keyring_absent} real_dom={loaded} "
              f"url={dom.get('url', '')[:120]!r}")
        amazon = "amazon" in (dom.get("url", "") + dom.get("title", "")).lower()
        self.check("amazon_items", bool(items) and amazon,
                   {"items": len(items), "amazon_page": amazon,
                    "body_head": dom.get("body_head", "")[:160]}, info=True)
        # curl's status probe and Chrome's proxy path can disagree; report both
        # rather than calling the whole browse "unreachable" (v2 job 2984233).
        print(f"BROWSE_RESULT curl_allowlist_amazon="
              f"{'yes' if any('amazon' in u for u in reachable) else 'no'} "
              f"chrome_amazon={'yes' if amazon else 'no'} "
              f"url={dom.get('url', '')[:120]!r} title={dom.get('title', '')[:120]!r} "
              f"items={len(items)} body_bytes={dom.get('body_bytes', 0)} "
              f"screenshot_bytes={(info.get('screenshot') or {}).get('bytes', 0)} "
              f"dom_sha256={info.get('dom_sha256', '')[:16]} "
              f"body_head={dom.get('body_head', '')[:160]!r}")
        for item in items[:10]:
            print(f"AMAZON_ITEM asin={item.get('asin', '')} title={item.get('title', '')[:120]!r}")
        print(f"AMAZON_ITEMS count={len(items)}")

        # --- Amazon-SHAPED local mirror: prove item extraction when blocked ----
        mirror_url = (f"http://127.0.0.1:{os.environ.get('DESKMCP_FIXTURE_PORT', '0')}"
                      "/amazon")
        mirror = self.browse(mirror_url, label="browse_mirror")
        self.save("browse_mirror.json", mirror)
        mirror_dom = mirror.get("dom", {}) or {}
        mirror_items = mirror_dom.get("items", []) or []
        hard.append(self.check("mirror_browse_find_items", len(mirror_items) >= 5,
                               {"items": len(mirror_items),
                                "title": mirror_dom.get("title", ""),
                                "error": mirror.get("error", ""),
                                "synthetic": True}))
        print(f"MIRROR_BROWSE_RESULT items={len(mirror_items)} "
              f"screenshot_bytes={(mirror.get('screenshot') or {}).get('bytes', 0)} "
              f"title={mirror_dom.get('title', '')[:120]!r}")
        for item in mirror_items[:10]:
            print(f"MIRROR_ITEM asin={item.get('asin', '')} "
                  f"title={item.get('title', '')[:120]!r}")

        # --- redaction self-test over this suite's own artifacts ---------------
        self.call("browser.fixture_action", {"kind": "type", "target": "name",
                                             "value": SENTINEL})
        self.save("results.json", {"tests": self.results, "browse": info["requested_url"]})
        leaked = [str(p) for p in self.out.glob("*.json")
                  if SENTINEL in p.read_text()]
        if SENTINEL in (Path(self.c.run_root) / "events.jsonl").read_text():
            leaked.append("events.jsonl")
        hard.append(self.check("redaction_sentinel", not leaked, {"leaked_files": leaked}))
        print("REDACTION_SELF_TEST=" + ("CLEAN" if not leaked else "LEAK"))

        passed = sum(1 for r in self.results if r["status"] == "PASS")
        failed = [r["test"] for r in self.results if r["status"] == "FAIL"]
        self.save("results.json", {"tests": self.results, "failed": failed,
                                   "browse": info["requested_url"]})
        print(f"EXTRA_RESULT ok={sum(hard)}/{len(hard)} failed={','.join(failed) or 'none'} "
              f"artifacts={self.out}")
        return 0 if all(hard) else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=f"http://127.0.0.1:{os.environ.get('MCP_PORT', '49999')}/mcp")
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    return Suite(ap.parse_args().url, ap.parse_args().run_root).run()


if __name__ == "__main__":
    sys.exit(main())
