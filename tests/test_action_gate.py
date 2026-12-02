"""Action-gate exit code mapping tests (0 allow, 2 deny, 1 ask/fail-closed)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from verified_agent import gates


def _write_suite(tmp_path: Path, name: str, payload) -> Path:
    p = tmp_path / name
    p.write_text(json.dumps(payload), encoding="utf-8")
    return p


def test_action_gate_allow_exit_0(tmp_path: Path):
    suite = _write_suite(tmp_path, "allow.json", [
        {
            "id": "ok",
            "stub": {"output": "hello"},
            "checks": [{"name": "contains", "params": {"text": "hello"}}],
        }
    ])
    assert gates.run_suite_file(str(suite)) == 0


def test_action_gate_deny_exit_2(tmp_path: Path, capsys):
    suite = _write_suite(tmp_path, "deny.json", [
        {
            "id": "pii_case",
            "stub": {"output": "Contact jean.dupont@example.com now."},
            "checks": [{"name": "no_pii_leak"}],
        }
    ])
    rc = gates.run_suite_file(str(suite))
    captured = capsys.readouterr().out
    assert rc == 2
    assert "[DENY]" in captured
    assert "pii_case" in captured
    assert "no_pii_leak" in captured
    assert "jean.dupont@example.com" not in captured


def test_action_gate_ask_fail_closed_exit_1(tmp_path: Path, capsys):
    suite = _write_suite(tmp_path, "ask.json", [
        {
            "id": "bad_case",
            "stub": {"output": "hello"},
            "checks": [{"name": "unknown_check_xyz"}],
        }
    ])
    rc = gates.run_suite_file(str(suite))
    captured = capsys.readouterr().out
    assert rc == 1
    assert "[ASK]" in captured
    assert "unknown_check_xyz" in captured


def test_action_gate_env_or_usage_exit_1(tmp_path: Path):
    missing = tmp_path / "missing.json"
    assert gates.run_suite_file(str(missing)) == 1
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert gates.run_suite_file(str(bad)) == 1


def test_action_gate_cli_propagates_exit_code(tmp_path: Path):
    suite = _write_suite(tmp_path, "deny_cli.json", [
        {
            "id": "deny_cli",
            "stub": {"output": "Contact jean.dupont@example.com"},
            "checks": [{"name": "no_pii_leak"}],
        }
    ])
    cmd = [sys.executable, "-m", "verified_agent.gates", "run", str(suite)]
    p = subprocess.run(cmd, cwd=str(Path(__file__).resolve().parents[1]),
                       capture_output=True, text=True)
    assert p.returncode == 2
    assert "jean.dupont@example.com" not in (p.stdout + p.stderr)
