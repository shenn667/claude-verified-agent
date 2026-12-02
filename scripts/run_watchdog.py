#!/usr/bin/env python3
"""Watchdog wrapper for claude-verified-agent make targets.

Runs make demo/gates/all with timeout + stall detection, process-group kill,
bounded output capture, and additive JSON status summary.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

os.umask(0o077)

LAB_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TARGET_CMDS = {
    "demo": ["make", "demo"],
    "gates": ["make", "gates"],
    "all": ["make", "all"],
}


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _max_mtime_under(project_dir: str) -> float | None:
    try:
        abs_dir = os.path.abspath(project_dir)
        if not os.path.isdir(abs_dir):
            return None
        latest: float | None = None
        for root, dirs, files in os.walk(abs_dir, topdown=True, followlinks=False):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", ".pytest_cache")]
            for fname in files:
                fpath = os.path.join(root, fname)
                try:
                    if os.path.islink(fpath) or not os.path.isfile(fpath):
                        continue
                    mt = os.path.getmtime(fpath)
                except Exception:
                    continue
                if latest is None or mt > latest:
                    latest = mt
        return latest
    except Exception:
        return None


def _kill_process_group(proc: subprocess.Popen[str]) -> None:
    try:
        pgid = os.getpgid(proc.pid)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        return
    try:
        os.killpg(pgid, signal.SIGTERM)
    except Exception:
        pass
    try:
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                return
            time.sleep(0.1)
        if proc.poll() is None:
            os.killpg(pgid, signal.SIGKILL)
    except Exception:
        try:
            if proc.poll() is None:
                os.killpg(pgid, signal.SIGKILL)
        except Exception:
            pass


def run_with_watchdog(
    cmd_list: list[str],
    timeout: int = 900,
    stall_timeout: int = 300,
    project_dir: str | None = None,
) -> dict:
    try:
        timeout = int(timeout)
    except Exception:
        timeout = 900
    try:
        stall_timeout = int(stall_timeout)
    except Exception:
        stall_timeout = 300
    started_wall = time.time()
    started_iso = utcnow_iso()
    start_mono = time.monotonic()
    last_activity = [start_mono]
    lock = threading.Lock()
    out_buf = ["", ""]
    run_id = f"cva-wd-{int(started_wall)}-{os.getpid()}"

    try:
        proc = subprocess.Popen(
            cmd_list,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            start_new_session=True,
            cwd=project_dir or LAB_DIR,
            env=dict(os.environ, PYTHONUNBUFFERED="1"),
        )
    except Exception as ex:
        finished_iso = utcnow_iso()
        return {
            "job_id": run_id,
            "run_id": run_id,
            "status": "FAILED",
            "exit_code": 1,
            "started_at": started_iso,
            "finished_at": finished_iso,
            "duration_s": round(time.time() - started_wall, 3),
            "reason": "SPAWN_ERROR",
            "tail": [str(ex)[:500]],
            "command": cmd_list,
            "cwd": project_dir or LAB_DIR,
        }

    def _reader(stream, idx: int) -> None:
        try:
            while True:
                line = stream.readline()
                if not line:
                    break
                try:
                    out_buf[idx] += line
                    if len(out_buf[idx]) > 20000:
                        out_buf[idx] = out_buf[idx][-20000:]
                except Exception:
                    pass
                try:
                    with lock:
                        last_activity[0] = time.monotonic()
                except Exception:
                    pass
        except Exception:
            pass
        finally:
            try:
                stream.close()
            except Exception:
                pass

    t_out = threading.Thread(target=_reader, args=(proc.stdout, 0), daemon=True)
    t_err = threading.Thread(target=_reader, args=(proc.stderr, 1), daemon=True)
    t_out.start()
    t_err.start()

    status = "FAILED"
    reason = ""
    exit_code: int | None = None

    while True:
        rc = proc.poll()
        if rc is not None:
            exit_code = rc
            status = "DONE" if rc == 0 else "FAILED"
            reason = "" if rc == 0 else f"EXIT_{rc}"
            break
        now_mono = time.monotonic()
        elapsed = now_mono - start_mono
        if timeout > 0 and elapsed >= timeout:
            status = "TIMEOUT"
            reason = f"TIMEOUT_{timeout}s"
            _kill_process_group(proc)
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
            exit_code = proc.poll()
            break
        if stall_timeout > 0:
            with lock:
                last = last_activity[0]
            idle = now_mono - last
            if idle >= stall_timeout:
                file_recent = False
                try:
                    latest = _max_mtime_under(project_dir or LAB_DIR)
                    if latest is not None and (time.time() - float(latest)) < stall_timeout:
                        file_recent = True
                except Exception:
                    file_recent = False
                if not file_recent:
                    status = "STALLED"
                    reason = f"STALL_{stall_timeout}s"
                    _kill_process_group(proc)
                    try:
                        proc.wait(timeout=5)
                    except Exception:
                        pass
                    exit_code = proc.poll()
                    break
                with lock:
                    last_activity[0] = now_mono
        time.sleep(1.0)

    for t in (t_out, t_err):
        try:
            t.join(timeout=2)
        except Exception:
            pass
    try:
        if proc.poll() is None:
            proc.wait(timeout=2)
    except Exception:
        pass
    if exit_code is None:
        exit_code = proc.poll()

    combined = (out_buf[0] or "") + (("\n" + out_buf[1]) if out_buf[1] else "")
    if len(combined) > 12000:
        combined = combined[-12000:]
    tail_lines = [ln for ln in combined.splitlines() if ln.strip()][-20:]
    finished_iso = utcnow_iso()
    duration_s = round(time.time() - started_wall, 3)
    return {
        "job_id": run_id,
        "run_id": run_id,
        "status": status,
        "exit_code": exit_code if exit_code is not None else 1,
        "started_at": started_iso,
        "finished_at": finished_iso,
        "duration_s": duration_s,
        "reason": reason,
        "tail": tail_lines,
        "command": cmd_list,
        "cwd": project_dir or LAB_DIR,
        "timeout_s": timeout,
        "stall_timeout_s": stall_timeout,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Watchdog wrapper for claude-verified-agent targets")
    parser.add_argument("--target", choices=["demo", "gates", "all"], required=True)
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--stall-timeout", type=int, default=300)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    cmd = TARGET_CMDS[args.target]
    result = run_with_watchdog(
        cmd,
        timeout=args.timeout,
        stall_timeout=args.stall_timeout,
        project_dir=LAB_DIR,
    )
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"target={args.target} status={result['status']} exit_code={result['exit_code']} duration_s={result['duration_s']}")
        if result.get("reason"):
            print(f"reason={result['reason']}")
        for line in result.get("tail", [])[-20:]:
            print(line)
    return 0 if result["status"] == "DONE" and result["exit_code"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
