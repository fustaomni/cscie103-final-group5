# scripts/gateway_evaluator.py
"""The gateway's evaluator: a run request judged by runs.run_request, nothing started (D.143).

THE DECISION POINT. It holds the request contract and the policy that decides it, and it
neither takes a lock nor starts a process: the enforcer and the runner do those.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field

from contract_base import Contract
from spine import Decision, decide, evaluate

ROOT = Path(__file__).resolve().parent.parent
POLICY = ROOT / "policies" / "runs" / "run_request"
ENTRYPOINT = "data.runs.run_request.deny"
SUBJECT = "run_request"


class RunRequest(Contract):
    """run-request/v1: what the gateway is asked to run, judged before anything starts."""

    contract: Literal["run-request/v1"] = "run-request/v1"
    task: str = Field(min_length=1)
    declared: bool
    # D.149: a mutating task starts only while it holds its own lock in this worktree.
    mutating: bool = False
    exclusive: bool = True
    # F.184: a contracts/task-effects.toml that cannot be parsed stops every task but recovery.
    effects_readable: bool = True
    effects_problem: str = ""
    recovery: bool = False


def judge(request: RunRequest) -> Decision:
    """The policy's decision on the request; a verdict that cannot be reached refuses (M44)."""
    return decide(evaluate(request, SUBJECT, POLICY, ENTRYPOINT))
