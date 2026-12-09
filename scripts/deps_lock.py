# scripts/deps_lock.py
"""deps:lock -- re-resolve uv.lock and move no locked version (D.529).

THE GAP A BUILD SYSTEM FOUND. A [build-system] added to a project changes uv.lock -- the
project's own entry turns from virtual to editable -- while naming no new version. deps:add
refuses any change to a locked package and deps:upgrade needs one named, so neither re-locks
it, and uv sync --locked then refuses the stale lock.

PLAIN uv lock, THEN THE WHOLE LOCK JUDGED. uv lock keeps every pin it can but promises nothing,
so the lock is read before and after: every locked package keeps its version, none joins or
leaves, and the lock is current. A refusal, or a uv that fails, restores both files byte for
byte, exactly as deps:upgrade does.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract
from deps_add import _locked
from deps_upgrade import FILES, Uv, _uv
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
POLICY = ROOT / "policies" / "runs" / "deps_lock"
ENTRYPOINT = "data.runs.deps_lock.deny"
SUBJECT = "deps_lock"
COMMAND = "deps:lock"


class DepsLock(Contract):
    """deps-lock/v1: what a re-lock did to every locked package."""

    CONTRACT_ID: ClassVar[str] = "deps-lock/v1"

    contract: Literal["deps-lock/v1"] = "deps-lock/v1"
    lock_current: bool
    changed: tuple[str, ...]
    added: tuple[str, ...]
    removed: tuple[str, ...]


def observe(before: dict[str, str], after: dict[str, str], current: bool) -> DepsLock:
    """The lock before and after, as evidence: which versions moved, and which names did."""
    return DepsLock(
        lock_current=current,
        changed=tuple(sorted(n for n in before if n in after and after[n] != before[n])),
        added=tuple(sorted(set(after) - set(before))),
        removed=tuple(sorted(set(before) - set(after))),
    )


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT, uv: Uv = _uv) -> int:
    """deps:lock: re-resolve the lock, judge it whole, then keep it or restore both files."""
    del argv  # NOTHING IS NAMED: a named package is deps:upgrade's, never a re-lock's.
    saved = {name: (root / name).read_bytes() for name in FILES}

    def restore() -> None:
        for name, content in saved.items():
            (root / name).write_bytes(content)

    before = _locked(root)
    ran = uv(["uv", "lock"], root)
    if ran != 0:
        # A FAILED uv IS A HALT: whatever it left behind is undone before anything is said.
        restore()
        reason = f"uv lock exited {ran}; uv.lock and pyproject.toml are restored"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        detail = {"decision": stopped.model_dump(mode="json")}
        return enforce(announce(COMMAND, stopped, "deps_lock_failed", reason, detail))
    current = uv(["uv", "lock", "--check"], root) == 0
    state = observe(before, _locked(root), current)
    found = evaluate(state, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = {**state.model_dump(mode="json"), "decision": decision.model_dump(mode="json")}
    if decision.action != "proceed":
        restore()
        code = refusal_code(decision, "deps_lock_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = f"uv.lock re-resolved; all {len(before)} locked version(s) kept"
    return enforce(announce(COMMAND, decision, "deps_locked", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1:])))
