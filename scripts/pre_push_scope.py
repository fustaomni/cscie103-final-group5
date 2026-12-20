# scripts/pre_push_scope.py
"""runs.pre_push_scope: a push that only retires branches is not gated as a code push (F.222).

ONE READER OF GIT'S REF LINES. lefthook hands the pre-push hook's stdin to a single job, and
hook:fast-forward is that job, so it leaves the updates it observed in this checkout's .artifacts;
hook:gate reads and consumes them here. The offline gate is skipped only when every update
creates a refs/tags/archive/* tag or deletes a refs/heads/feature/* branch. A record that is
missing or unreadable, an empty one, or any other update runs the full gate.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from contract_base import Contract
from push_lineage import SCOPE, PushUpdates, RefUpdate
from spine import decide, evaluate

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "pre_push_scope"
POLICY = ROOT / "policies" / "runs" / "pre_push_scope"
ENTRYPOINT = "data.runs.pre_push_scope.deny"


class PushScope(Contract):
    """pre-push-scope/v1: whether the push's ref lines were read, and the updates they named."""

    contract: Literal["pre-push-scope/v1"] = "pre-push-scope/v1"
    read: bool
    updates: tuple[RefUpdate, ...] = ()


def observe(path: Path = SCOPE) -> PushScope:
    """The updates hook:fast-forward left, consumed; a missing or unreadable record is unread."""
    try:
        pushed = PushUpdates.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError):
        return PushScope(read=False)
    path.unlink(missing_ok=True)
    return PushScope(read=True, updates=pushed.updates)


def retiring(scope: PushScope) -> bool:
    """True only when runs.pre_push_scope finds nothing in the push but retirements."""
    return decide(evaluate(scope, SUBJECT, POLICY, ENTRYPOINT)).action == "proceed"
