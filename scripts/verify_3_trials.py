#!/usr/bin/env python3
"""3 independent verification trials for claude-verified-agent.

Runs py_compile on touched files, pytest tests -q, and make gates (or watchdog
equivalent) in 3 separate subprocess trials. Verdict PASS 3/3 only if all pass.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.umask(0o077)

REPO = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
TOUCHED = [
    "src/verified_agent/__init__.py",
    "src/verified_agent/agent.py",
    "src/verified_agent/gates.py",
    "src/verified_agent/memory.py",
    "demo/demo.py",
    "scripts/run_watchdog.py",
    "scripts/verify_3_trials.py",
    "tests/test_action_gate.py",
    "tests/test_watchdog_backends.py",
    "Makefile",
    "README.md",
]


def run_cmd(cmd: list[str], cwd: Path, env: dict | None = None) -> tuple[int, str]:
    try:
        p = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            env=env or dict(os.environ),
            timeout=900,
        )
        out = (p.stdout or "") + (("\n" + p.stderr) if p.stderr else "")
        return p.returncode, out[-4000:]
    except subprocess.TimeoutExpired as ex:
        out = ((ex.stdout or "") + "\n" + (ex.stderr or ""))[-4000:]
        return 124, out + "\nTIMEOUT"
    except Exception as ex:
        return 1, str(ex)


def trial_once(trial_no: int) -> bool:
    print(f"== Trial {trial_no}/3")
    trial_tmp = Path(tempfile.mkdtemp(prefix=f"cva-trial-{trial_no}-"))
    env = dict(os.environ)
    env["TMPDIR"] = str(trial_tmp)
    env["PYTHONUNBUFFERED"] = "1"
    ok = True

    py_files = [f for f in TOUCHED if f.endswith(".py")]
    cmd = [PYTHON, "-m", "py_compile", *py_files]
    rc, out = run_cmd(cmd, REPO, env=env)
    print(f"[trial {trial_no}] py_compile rc={rc}")
    if rc != 0:
        print(out[-1200:])
        ok = False

    cmd = [PYTHON, "-m", "pytest", "tests", "-q"]
    rc, out = run_cmd(cmd, REPO, env=env)
    print(f"[trial {trial_no}] pytest rc={rc}")
    if rc != 0:
        print(out[-1200:])
        ok = False
    else:
        # print summary line
        for line in out.splitlines()[-5:]:
            print(line)

    cmd = ["make", "gates"]
    rc, out = run_cmd(cmd, REPO, env=env)
    print(f"[trial {trial_no}] make gates rc={rc}")
    if rc != 0:
        print(out[-1200:])
        ok = False

    # cleanup trial tmp
    try:
        shutil.rmtree(trial_tmp, ignore_errors=True)
    except Exception:
        pass
    # also clean common /tmp leftovers created by this trial pattern
    try:
        tmp_root = Path("/tmp")
        for child in tmp_root.glob(f"cva-trial-{trial_no}-*"):
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
    except Exception:
        pass

    print(f"[trial {trial_no}] {'PASS' if ok else 'FAIL'}")
    return ok


def main() -> int:
    start = time.time()
    results = []
    for i in range(1, 4):
        results.append(trial_once(i))
    passed = sum(1 for r in results if r)
    verdict = f"VERDICT: PASS {passed}/3" if passed == 3 else f"VERDICT: FAIL {passed}/3"
    print(verdict)
    print(f"duration_s={round(time.time() - start, 2)}")
    # final cleanup of any stray /tmp trial dirs from this script
    try:
        for child in Path("/tmp").glob("cva-trial-*"):
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
    except Exception:
        pass
    return 0 if passed == 3 else 1


if __name__ == "__main__":
    raise SystemExit(main())
