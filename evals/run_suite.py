#!/usr/bin/env python3
"""Run the deterministic fixture suite against the loopback fixture server.

    python3 -I evals/run_suite.py --tasks-dir evals/tasks \
        --run-dir "$RUN_ROOT/evals" --server-port "$DESKMCP_FIXTURE_PORT"

Each task gets its own subdirectory and its own short-lived server on loopback,
so checkers cannot see another task's state. `setup` actions are replayed over
the same /action connector endpoint that the MCP `browser.fixture_action` tool
uses; later an agent loop can replace the replay. Results are checker-driven.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from checkers import check  # noqa: E402

PROJECT = HERE.parent


def post_action(port, action, timeout=10):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/action",
        data=json.dumps(action).encode(), method="POST",
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def wait_ready(port, proc, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as r:
                if r.status == 200:
                    return True
        except (OSError, urllib.error.HTTPError):
            time.sleep(0.2)
    return False


def trace_stats(run_dir: Path):
    """Steps-to-success, tool calls and the pixel-vs-structured-grounding ratio."""
    p = run_dir / "events.jsonl"
    stats = {"tool_calls": 0, "steps_to_success": None, "pixel_calls": 0,
             "structured_calls": 0, "screenshot_to_structured_ratio": None}
    if not p.is_file():
        return stats
    events = []
    for line in p.read_text(errors="ignore").splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            continue
    stats["tool_calls"] = len(events)
    stats["steps_to_success"] = max((e.get("step", 0) for e in events), default=None)
    stats["pixel_calls"] = sum(e.get("tool", "").startswith("desktop.screenshot")
                               or e.get("tool", "").startswith("desktop.click")
                               for e in events)
    stats["structured_calls"] = sum(e.get("tool", "").startswith(("browser.", "desktop.a11y"))
                                    for e in events)
    if stats["structured_calls"]:
        stats["screenshot_to_structured_ratio"] = round(
            stats["pixel_calls"] / stats["structured_calls"], 3)
    return stats


def run_task(task, run_dir, port):
    td = run_dir / "tasks" / task["id"]
    td.mkdir(parents=True, exist_ok=True)
    server = HERE / "fixtures" / "server.py"
    proc = subprocess.Popen([sys.executable, "-I", str(server),
                             "--port", str(port), "--run-dir", str(td)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not wait_ready(port, proc):
            return {"id": task["id"], "passed": False,
                    "reason": "fixture server failed to start", "walltime_hint": "server"}
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
            (td / "page.html").write_bytes(r.read())
        for action in task.get("setup", []):
            reply = post_action(port, action)
            if not reply.get("ok"):
                return {"id": task["id"], "passed": False,
                        "reason": f"setup action failed: {action}",
                        "walltime_hint": "setup"}
        t0 = time.monotonic()
        result = check(task, td)
        result["elapsed_ms"] = int((time.monotonic() - t0) * 1000)
        result["steps_allowance"] = task.get("steps_allowance", 50)
        return result
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks-dir", default=str(HERE / "tasks"))
    ap.add_argument("--run-dir", default=".")
    ap.add_argument("--server-port", type=int, default=18000)
    ap.add_argument("--server-ports", default=os.environ.get("DESKMCP_EVAL_PORTS", ""),
                    help="allocator-claimed comma-separated ports, one per task")
    ap.add_argument("--results", default=str(HERE / "results" / "summary.json"))
    args = ap.parse_args()
    run_dir = Path(args.run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    tasks = sorted(Path(args.tasks_dir).glob("*.json"))
    # v1 used server_port+i, which could land on another job's listener. In v2
    # every fixture server binds an individually claimed loopback port.
    try:
        ports = [int(p) for p in args.server_ports.split(",") if p.strip()]
    except ValueError:
        ports = []
    if not ports:
        ports = [args.server_port + i for i in range(len(tasks))]
    if len(ports) < len(tasks):
        print(f"EVAL_SUMMARY passed=0/{len(tasks)} reason=not_enough_claimed_ports "
              f"ports={len(ports)}")
        return 1
    results = []
    for i, tf in enumerate(tasks):
        task = json.loads(tf.read_text())
        r = run_task(task, run_dir, ports[i])
        results.append(r)
        print(f"EVAL {r['id']} passed={r['passed']} reason={r['reason']}")
    passed = sum(r["passed"] for r in results)
    summary = {"tasks": len(results), "passed": passed,
               "success_at_50_steps": passed,
               "results": results, "trace": trace_stats(run_dir.parent),
               "judge": "programmatic checkers (no LLM judge)",
               "job_id": os.environ.get("SLURM_JOB_ID", "unknown")}
    out = Path(args.results)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(f"EVAL_SUMMARY passed={passed}/{len(results)} "
          f"tool_calls={summary['trace']['tool_calls']} "
          f"pixel/structured={summary['trace']['screenshot_to_structured_ratio']} "
          f"results={out}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
