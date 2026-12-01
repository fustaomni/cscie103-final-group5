# scripts/gate_reuse.py
"""A gate a clean run already passed for this tree is reused, never run again (D.519).

ONE TREE, GATED ONCE PER PLACE. check, the pre-push hook and pr's snapshot gate each ran the
offline gate on the same tree. A pass is the tree's, not the commit's: the newest check or
check:offline record for the tree decides, and it counts only when it passed from a clean
checkout, in a ledger whose hash chain holds. CI still runs every gate from a fresh checkout.
"""

from __future__ import annotations

from pathlib import Path

from run_ledger import RunRecord, verify

GATES = ("check", "check:offline")


def passed_for_tree(tree: str, ledger: Path) -> bool:
    """Whether the newest gate run recorded for this tree passed clean, in an intact ledger."""
    if not ledger.exists() or not verify(ledger).intact:
        return False
    latest: RunRecord | None = None
    for line in ledger.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = RunRecord.model_validate_json(line)
        if record.task in GATES and record.tree == tree:
            latest = record
    return latest is not None and latest.verdict == "pass" and latest.clean is True
