"""Watchdog and additive backend/summary contract tests."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from verified_agent import AgentConfig, VerifiedAgent, emit_summary, print_status

REPO = Path(__file__).resolve().parents[1]
CORPUS = REPO / "demo" / "corpus"


def test_ask_payload_has_additive_scores_and_counts(tmp_path):
    agent = VerifiedAgent(AgentConfig(corpus_dir=CORPUS, workspace_dir=tmp_path))
    p = agent.ask("How does the verified agent generate answers with citations?")
    assert "scores" in p
    assert isinstance(p["scores"], dict)
    assert "max_score" in p["scores"]
    assert "fidelity" in p["scores"]
    assert "gate_passed" in p["scores"]
    assert "rejected" in p
    assert isinstance(p["rejected"], bool)
    assert "backtracks_count" in p
    assert isinstance(p["backtracks_count"], int)
    # existing backends shape preserved
    assert set(["memory", "rag", "gate"]).issubset(set(p["backends"].keys()))


def test_emit_summary_and_print_status_json(tmp_path, capsys):
    agent = VerifiedAgent(AgentConfig(corpus_dir=CORPUS, workspace_dir=tmp_path))
    result = agent.ask("What is the best sourdough bread recipe?")
    summary = emit_summary(result, json_mode=False)
    for k in ["job_id", "status", "exit_code", "reason", "tail", "scores", "rejected", "backtracks_count", "backends"]:
        assert k in summary
    assert isinstance(summary["tail"], list)
    s = emit_summary(result, json_mode=True)
    doc = json.loads(s)
    assert doc["status"] in {"DONE", "FAILED", "STALLED", "TIMEOUT"}
    print_status(result, json_mode=True)
    out = capsys.readouterr().out.strip().splitlines()[-1]
    doc2 = json.loads(out)
    assert doc2["exit_code"] in (0, 1, 2)


def test_watchdog_json_summary_compatible(tmp_path):
    cmd = [sys.executable, "scripts/run_watchdog.py", "--target", "gates", "--json",
           "--timeout", "300", "--stall-timeout", "120"]
    p = subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True)
    assert p.returncode in (0, 1)
    # stdout should be JSON line(s); parse last non-empty line
    lines = [ln for ln in p.stdout.splitlines() if ln.strip()]
    doc = json.loads(lines[-1])
    for k in ["job_id", "run_id", "status", "exit_code", "started_at", "finished_at", "duration_s", "reason", "tail"]:
        assert k in doc
    assert doc["status"] in {"DONE", "FAILED", "TIMEOUT", "STALLED"}
    assert isinstance(doc["tail"], list)
