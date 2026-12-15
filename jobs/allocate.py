#!/usr/bin/env python3
"""Node-local, collision-proof allocator for agent desktops (IN-JOB ONLY).

v1 derived displays and ports from the job id with modulo arithmetic, and every
readiness gate checked *liveness*, not ownership: two jobs on one node could
silently share an X display or a port and still report a green run. Here each
resource is reserved with an O_CREAT|O_EXCL claim file in a shared node-local
directory (`/tmp/deskmcp_claims`, mode 1777 so other users' jobs can claim too),
and ports come from binding 127.0.0.1:0 while the socket is held. Foreign or
unreadable claims are treated as live; stale claims are reclaimed only when
their PID is dead and they are older than the TTL.

    python3 -I -B jobs/allocate.py --run-root "$RUN_ROOT" \
        --emit "$RUN_ROOT/allocation.env"
    python3 -I -B jobs/allocate.py --run-root "$RUN_ROOT" --release

The env file is shell-safe (numbers, paths and a 16-hex run token only) and is
sourced by jobs/env.sh. No credentials are read; no service is contacted.
"""
from __future__ import annotations

import argparse
import contextlib
import errno
import fcntl
import json
import os
import secrets
import socket
import sys
import time
from pathlib import Path

CLAIM_DIR_DEFAULT = "/tmp/deskmcp_claims"      # node-local, like /tmp/.X11-unix
TTL = 24 * 3600                              # > job.max_walltime (02:00:00)
PORT_NAMES = ("CDP_PORT", "MCP_PORT", "DESKMCP_FIXTURE_PORT", "VNC_PORT",
              "WEB_PORT", "DESKMCP_SIDECAR_PORT")
EVAL_PORT_COUNT = 8
DISPLAY_RANGE = range(100, 1000)
CANDIDATE_TRIES = 64


def env_int(name, default=0):
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def claims_dir():
    d = os.environ.get("DESKMCP_CLAIM_DIR") or CLAIM_DIR_DEFAULT
    # Claims must be node-local: Lustre/$SCRATCH O_EXCL is not a safe mutex here.
    if not d.startswith("/tmp/"):
        raise RuntimeError("DESKMCP_CLAIM_DIR must be a node-local /tmp/... path")
    return Path(d)


def prepare_dir(d: Path):
    d.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(d, 0o1777)                  # our own dir, shared across users
    except OSError:
        pass


def read_claim(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None                         # foreign/unreadable: treat as live


def pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


@contextlib.contextmanager
def claim_lock(d: Path, name: str):
    """Serialize read/verify/unlink/create on one claim (flock, no TOCTOU)."""
    locks = d / ".locks"
    locks.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(locks, 0o1777)
    except OSError:
        pass
    path = locks / name
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o666)
    try:
        os.chmod(path, 0o666)               # other users' jobs must flock too
    except OSError:
        pass
    with os.fdopen(fd, "r+") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def claim(d: Path, name: str, entry: dict):
    """Atomically reserve `name`, reclaiming only dead, expired claims."""
    p = d / name
    with claim_lock(d, name):
        for _ in range(2):
            try:
                fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                old = read_claim(p)
                if (not old or pid_alive(old.get("pid")) or
                        time.time() - float(old.get("ts", time.time())) < TTL):
                    return None
                try:
                    p.unlink()               # bounded: reap one expired claim
                except OSError:
                    return None
                continue
            except OSError as exc:
                if exc.errno == errno.EACCES:
                    return None
                raise
            with os.fdopen(fd, "w") as f:
                json.dump(entry, f, sort_keys=True)
                f.write("\n")
            return p
    return None


def display_candidates():
    # Job id only orders the search; the claim is the reservation. No modulo
    # display assignment, and no 8-task-per-job SLOT limit.
    hint = 100 + ((env_int("SLURM_JOB_ID") * 8 +
                   env_int("SLURM_ARRAY_TASK_ID")) % len(DISPLAY_RANGE))
    order = list(DISPLAY_RANGE)
    i = order.index(hint)
    return order[i:] + order[:i]


def display_free(n: int):
    for p in (Path(f"/tmp/.X{n}-lock"), Path(f"/tmp/.X11-unix/X{n}")):
        if p.exists():
            return False
    return True


def base_entry(token: str, resource: str):
    # The allocator exits at once; its PARENT (the job script shell) lives for
    # the whole job and is the PID that keeps a claim from looking stale.
    return {"job_id": os.environ.get("SLURM_JOB_ID", ""),
            "array_task_id": os.environ.get("SLURM_ARRAY_TASK_ID", ""),
            "pid": os.getppid(), "node": os.environ.get("SLURMD_NODENAME", ""),
            "ts": time.time(), "claim_token": token, "resource": resource}


def allocate_port(d: Path, token: str, held: list, used: set, claims: dict):
    for _ in range(CANDIDATE_TRIES):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
            if port in used:
                s.close()
                continue
            name = f"port.{port}"
            p = claim(d, name, base_entry(token, f"127.0.0.1:{port}"))
            if p is None:
                s.close()
                continue
            s.listen(1)                      # hold the bind until allocation.json
            held.append(s)
            used.add(port)
            claims.setdefault("ports", {})[name] = str(p)
            return port
        except OSError:
            s.close()
    raise RuntimeError("no claimable loopback port after bounded attempts")


def write_outputs(root: Path, emit: Path, doc: dict):
    root.mkdir(parents=True, exist_ok=True)
    path = root / "allocation.json"
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    os.chmod(path, 0o600)
    lines = ["# Generated by jobs/allocate.py inside the Slurm job; source only."]
    for key, val in (("DISP", doc["display"]), ("DISPLAY", f":{doc['display']}"),
                     *[(k, v) for k, v in doc["ports"].items()],
                     ("DESKMCP_EVAL_PORTS", ",".join(str(p) for p in doc["eval_ports"])),
                     ("DESKMCP_CLAIM_TOKEN", doc["claim_token"]),
                     ("DESKMCP_ALLOC_ID", doc["alloc_id"]),
                     ("DESKMCP_CLAIM_DIR", str(doc["claims_dir"])),
                     ("DESKMCP_ALLOCATION", str(path)),
                     ("TMP", doc["tmp"]), ("XDG_CACHE_HOME", doc["xdg_cache_home"]),
                     ("HF_HOME", doc["hf_home"])):
        lines.append(f"export {key}='{val}'")
    emit.write_text("\n".join(lines) + "\n")
    os.chmod(emit, 0o600)
    return path


def allocate(root: Path, emit: Path):
    d = claims_dir()
    prepare_dir(d)
    token = secrets.token_hex(8)            # 16 hex: below scrubber's key pattern
    job = os.environ.get("SLURM_JOB_ID", "")
    task = os.environ.get("SLURM_ARRAY_TASK_ID", "")
    # Job/array id plus THIS allocator's PID: two allocations inside one job
    # (probes, sidecars) must not share TMP or the Lustre caches either. The PID
    # is not the claim token, so paths never leak the token into provenance.
    alloc_id = f"{os.getpid():x}"
    slot = f"{job}{'_' + task if task else ''}_{alloc_id}"
    tmpdir = os.environ.get("SLURM_TMPDIR", "/tmp")
    held, used, claims = [], set(), {"display": ""}
    try:
        disp = None
        for n in display_candidates():
            if not display_free(n):
                continue
            p = claim(d, f"display.{n}", base_entry(token, f":{n}"))
            if p:
                claims["display"] = str(p)
                disp = n
                break
        if disp is None:
            raise RuntimeError("no claimable X display")
        ports = {name: allocate_port(d, token, held, used, claims)
                 for name in PORT_NAMES}
        eval_ports = [allocate_port(d, token, held, used, claims)
                      for _ in range(EVAL_PORT_COUNT)]
        scratch = os.environ.get("DESKMCP_SCRATCH") or \
            os.path.join(os.environ.get("SCRATCH", "/scratch/rahimk"), "slurm-deskmcp")
        doc = {
            "schema": 1, "job_id": job, "array_task_id": task,
            "node": os.environ.get("SLURMD_NODENAME", ""), "pid": os.getppid(),
            "claim_token": token, "alloc_id": alloc_id, "claims_dir": str(d),
            "claims": claims,
            "display": disp, "ports": ports, "eval_ports": eval_ports,
            "tmp": f"{tmpdir}/deskmcp_{slot}",
            "xdg_cache_home": f"{scratch}/cache/{slot}",
            "hf_home": f"{scratch}/hf_cache/{slot}",
            "run_root": str(root), "created": time.time(),
        }
        path = write_outputs(root, emit, doc)
        print(f"ALLOC_RESULT ok=yes display=:{disp} ports={len(ports) + len(eval_ports)} "
              f"claims={len(claims['ports']) + 1} allocation={path} "
              f"claim_dir={d} token_len={len(token)}")
        return 0
    finally:
        for s in held:                      # services bind immediately after
            s.close()


def release(root: Path, token: str):
    p = root / "allocation.json"
    doc = json.loads(p.read_text())
    expected = token or doc.get("claim_token", "")
    removed, kept = 0, []
    paths = [doc.get("claims", {}).get("display", "")] + \
        list(doc.get("claims", {}).get("ports", {}).values())
    for name in filter(None, paths):
        f = Path(name)
        info = read_claim(f)
        if info and info.get("claim_token") == expected and \
                info.get("claim_token") == doc.get("claim_token"):
            try:
                f.unlink()
                removed += 1
                continue
            except OSError:
                pass
        kept.append(name)
    print(f"ALLOC_RELEASE removed={removed} kept={len(kept)}")
    return 0 if not kept else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-root", default=os.environ.get("RUN_ROOT", "."))
    ap.add_argument("--emit", default="")
    ap.add_argument("--release", action="store_true")
    ap.add_argument("--token", default=os.environ.get("DESKMCP_CLAIM_TOKEN", ""))
    args = ap.parse_args()
    root = Path(args.run_root)
    try:
        if args.release:
            return release(root, args.token)
        emit = Path(args.emit) if args.emit else root / "allocation.env"
        return allocate(root, emit)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"ALLOC_RESULT ok=no error={type(exc).__name__}: {str(exc)[:200]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
