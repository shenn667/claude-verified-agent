"""claude-verified-agent: end-to-end verified agent over 3 local pillars."""

__version__ = "0.2.0"

from .agent import AgentConfig, VerifiedAgent, ask, emit_summary, print_status  # noqa: F401
from .gates import run_gate  # noqa: F401
