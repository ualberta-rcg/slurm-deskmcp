#!/usr/bin/env python3
"""Programmatic checkers for the local fixtures. No LLM judge, no network.

    python3 -I evals/checkers.py --self-test

`check(task, run_dir)` reads only files under run_dir and returns
{id, passed, reason, walltime_hint}.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

STATE_NAME = "fixture_state.json"


def _state(run_dir: Path):
    path = run_dir / STATE_NAME
    return json.loads(path.read_text()) if path.is_file() else {}


def _result(task, passed, reason, hint="deterministic checker"):
    return {"id": task.get("id", "?"), "passed": bool(passed),
            "reason": reason, "walltime_hint": hint}


def _contains(actual, expected):
    """Dict/list containment so a checker can assert part of the state."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            k in actual and _contains(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return isinstance(actual, list) and all(
            any(_contains(a, e) for a in actual) for e in expected)
    return actual == expected


def check(task, run_dir):
    run_dir = Path(run_dir)
    name = task.get("checker", {}).get("name", "")
    expect = task.get("checker", {}).get("expect", {})
    state = _state(run_dir)

    if name == "state_contains":
        missing = [k for k, v in expect.items() if not _contains(state.get(k), v)]
        return _result(task, not missing,
                       "state matches" if not missing else f"state mismatch: {missing}")

    if name == "state_clean":
        bad = [k for k, v in expect.items() if state.get(k) != v]
        return _result(task, not bad, "state clean" if not bad else f"dirty keys: {bad}")

    if name == "page_title":
        page = run_dir / "page.html"
        if not page.is_file():
            return _result(task, False, "page.html not captured")
        m = re.search(r"<title>([^<]*)</title>", page.read_text())
        return _result(task, bool(m) and m.group(1) == expect.get("title"),
                       f"title={m.group(1) if m else 'missing'}")

    if name == "dom_markers":
        page = run_dir / "page.html"
        if not page.is_file():
            return _result(task, False, "page.html not captured")
        html = page.read_text()
        missing = [m for m in expect.get("markers", []) if m not in html]
        return _result(task, not missing,
                       "DOM markers present" if not missing else f"missing: {missing}")

    if name == "file_content":
        f = run_dir / expect.get("file", "")
        if not f.is_file():
            return _result(task, False, f"{f.name} not created")
        text = f.read_text()
        ok = text == expect.get("text") and all(
            x in state.get("files", []) for x in expect.get("state_files", []))
        return _result(task, ok, f"content={text!r}")

    if name == "pdf_text":
        f = run_dir / expect.get("file", "")
        if not f.is_file():
            return _result(task, False, f"{f.name} not created")
        data = f.read_bytes()
        ok = data.startswith(b"%PDF-") and expect.get("text", "").encode() in data
        return _result(task, ok, f"pdf_bytes={len(data)}")

    if name == "csv_value":
        f = run_dir / expect.get("file", "")
        if not f.is_file():
            return _result(task, False, f"{f.name} not created")
        text = f.read_text()
        ok = expect.get("row", "") in text and state.get("csv_value") == expect.get("state_value")
        return _result(task, ok, f"csv={text.strip()!r}")

    return _result(task, False, f"unknown checker {name}")


def self_test():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / STATE_NAME).write_text(json.dumps(
            {"clicks": ["go"], "typed": {"name": "adesk"},
             "submits": [{"target": "go", "value": "adesk"}],
             "out": "submitted:adesk", "files": ["note.txt"],
             "csv_value": "42", "reset_count": 1}))
        (d / "note.txt").write_text("hello\n")
        (d / "page.html").write_text('<title>adesk fixture ready</title> id="out"')
        (d / "fixture.pdf").write_bytes(b"%PDF-1.4 adesk fixture pdf marker")
        (d / "sheet.csv").write_text("item,value\ncell,42\n")
        assert check({"id": "p", "checker": {"name": "state_contains",
                      "expect": {"typed": {"name": "adesk"}}}}, d)["passed"]
        assert not check({"id": "n", "checker": {"name": "state_contains",
                          "expect": {"typed": {"name": "other"}}}}, d)["passed"]
        assert check({"id": "t", "checker": {"name": "page_title",
                      "expect": {"title": "adesk fixture ready"}}}, d)["passed"]
        assert check({"id": "f", "checker": {"name": "file_content",
                      "expect": {"file": "note.txt", "text": "hello\n",
                                 "state_files": ["note.txt"]}}}, d)["passed"]
        assert check({"id": "pdf", "checker": {"name": "pdf_text",
                      "expect": {"file": "fixture.pdf",
                                 "text": "adesk fixture pdf marker"}}}, d)["passed"]
        assert check({"id": "csv", "checker": {"name": "csv_value",
                      "expect": {"file": "sheet.csv", "row": "cell,42",
                                 "state_value": "42"}}}, d)["passed"]
    print("CHECKERS_SELF_TEST=PASS")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--task", default="")
    ap.add_argument("--run-dir", default=".")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    task = json.loads(Path(args.task).read_text())
    print(json.dumps(check(task, args.run_dir), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
