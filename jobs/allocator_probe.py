#!/usr/bin/env python3
"""In-job concurrency probe for jobs/allocate.py (stdlib, no credentials).

Launches N allocator children against one shared node-local claim directory,
plus a foreign live claim and an expired claim, then asserts: no display/port/
TMP/run_root collisions, the foreign claim was never stolen, the expired claim
was reclaimed by one of our children, and --release removes only our claims.

Prints ALLOC_CONCURRENCY ok=N/N conflicts=0 ...; never prints a claim token.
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
sys.path.insert(0, str(HERE))
import allocate  # noqa: E402


def spawn(claim_dir: Path, root: Path):
    env = dict(os.environ)
    env["DESKMCP_CLAIM_DIR"] = str(claim_dir)
    return subprocess.Popen(
        [sys.executable, "-I", "-B", str(HERE / "allocate.py"),
         "--run-root", str(root), "--emit", str(root / "allocation.env")],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)


def collisions(docs):
    """Return (conflict_count, details) across displays, ports and paths."""
    seen = {}
    conflicts = []
    for i, doc in enumerate(docs):
        keys = ([f"display:{doc.get('display')}"] +
                [f"port:{p}" for p in list((doc.get("ports") or {}).values()) +
                 list(doc.get("eval_ports") or [])] +
                [f"tmp:{doc.get('tmp')}", f"run:{doc.get('run_root')}",
                 f"cache:{doc.get('xdg_cache_home')}", f"hf:{doc.get('hf_home')}"])
        for key in keys:
            if key in seen:
                conflicts.append(f"{key}:w{seen[key]}/w{i}")
            seen[key] = i
    return len(conflicts), conflicts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    ap.add_argument("--claim-dir", required=True)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    base = Path(args.run_root) / "allocator_concurrency"
    base.mkdir(parents=True, exist_ok=True)
    claim_dir = Path(args.claim_dir)
    claim_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(claim_dir, 0o1777)

    candidates = allocate.display_candidates()
    foreign_display, stale_display = candidates[0], candidates[1]
    foreign = claim_dir / f"display.{foreign_display}"
    stale = claim_dir / f"display.{stale_display}"
    # A live foreign owner must never be stolen.
    foreign.write_text(json.dumps({
        "job_id": "foreign", "array_task_id": "", "pid": os.getpid(),
        "node": os.environ.get("SLURMD_NODENAME", ""), "ts": time.time(),
        "claim_token": "foreignlive", "resource": f":{foreign_display}"}) + "\n")
    # An expired, dead-PID claim is the only kind we may reclaim.
    stale.write_text(json.dumps({
        "job_id": "expired", "array_task_id": "", "pid": 999999999,
        "node": os.environ.get("SLURMD_NODENAME", ""),
        "ts": time.time() - allocate.TTL - 60,
        "claim_token": "expired", "resource": f":{stale_display}"}) + "\n")

    procs = [(i, spawn(claim_dir, base / f"w{i}")) for i in range(args.workers)]
    outs = []
    for i, p in procs:
        try:
            out = p.communicate(timeout=120)[0]
        except subprocess.TimeoutExpired:
            p.kill()
            out = "TIMEOUT"
        outs.append((i, p.returncode, out.strip().splitlines()[-1] if out.strip() else ""))

    docs = []
    for i, _, out in outs:
        path = base / f"w{i}" / "allocation.json"
        try:
            docs.append(json.loads(path.read_text()))
        except (OSError, ValueError):
            print(f"ALLOC_CHILD worker={i} out={out[:200]}")
    n_conf, details = collisions(docs)
    foreign_info = allocate.read_claim(foreign)
    stale_info = allocate.read_claim(stale)
    foreign_intact = bool(foreign_info and foreign_info.get("claim_token") == "foreignlive")
    tokens = {d.get("claim_token") for d in docs}
    stale_reclaimed = bool(stale_info and stale_info.get("claim_token") in tokens)
    claim_counts_ok = all(
        1 + len((d.get("claims") or {}).get("ports") or {}) ==
        1 + len(d.get("ports") or {}) + len(d.get("eval_ports") or []) for d in docs)
    same_claim_dir = all(str(d.get("claims_dir")) == str(claim_dir) for d in docs)

    released = 0
    for d in docs:
        root = Path(d["run_root"])
        released += 0 if allocate.release(root, d["claim_token"]) else 1
    leftovers = [p.name for p in claim_dir.iterdir()
                 if p.name.startswith(("display.", "port.")) and p.name != foreign.name]
    foreign.unlink(missing_ok=True)  # clean up our own fixture claim

    for i, rc, out in outs:
        print(f"ALLOC_CHILD worker={i} rc={rc} {out[:200]}")
    for d in details[:10]:
        print(f"ALLOC_CONFLICT {d}")
    ok = (len(docs) == args.workers and all(rc == 0 for _, rc, _ in outs) and
          n_conf == 0 and foreign_intact and stale_reclaimed and
          claim_counts_ok and same_claim_dir and released == args.workers and
          not leftovers and foreign_display not in {d.get("display") for d in docs})
    print(f"ALLOC_CONCURRENCY ok={len(docs)}/{args.workers} conflicts={n_conf} "
          f"foreign_intact={str(foreign_intact).lower()} "
          f"stale_reclaimed={str(stale_reclaimed).lower()} "
          f"claim_counts={'ok' if claim_counts_ok else 'BAD'} "
          f"released={released}/{args.workers} leftovers={len(leftovers)}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
