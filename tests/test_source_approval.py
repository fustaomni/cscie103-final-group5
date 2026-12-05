# tests/test_source_approval.py
"""Every Enefit source is approved before ingestion code (C.16, SRC-001 to SRC-007).

REAL OPA JUDGES EVERY PROOF: source-approval/v1 validates the observation and
runs.source_approval decides, so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

from typing import Literal

import source_approval
from source_approval import SOURCES, Approval, SourceApproval

HASH = "0" * 64


def _approval(source: str, *, approved: bool = True, schema_hash: str = HASH) -> Approval:
    state: Literal["APPROVED", "PROFILED"] = "APPROVED" if approved else "PROFILED"
    return Approval(source=source, profile="", schema_hash=schema_hash, state=state)


ALL = tuple(_approval(source) for source in SOURCES)


def _judged(touched: tuple[str, ...], approvals: tuple[Approval, ...]) -> tuple[str, str]:
    observed = SourceApproval(expected=SOURCES, approvals=approvals, touched=touched)
    decision, said = source_approval.judge(observed)
    return decision.action, said


def test_an_approved_source_with_its_hash_proceeds() -> None:
    """C.16: the passing case, so each refusal below is the rule biting."""
    action, said = _judged(("train",), ALL)
    assert action == "proceed", said


def test_an_ingestion_change_for_an_unapproved_source_is_refused() -> None:
    """C.16: ingestion code for a source waits for that source's approval."""
    approvals = (_approval("train", approved=False), *ALL[1:])
    action, said = _judged(("train",), approvals)
    assert action != "proceed"
    assert "train" in said


def test_an_ingestion_change_missing_its_schema_hash_is_refused() -> None:
    """C.16: an approval without the schema hash it approved proves no schema."""
    approvals = (_approval("train", schema_hash=""), *ALL[1:])
    action, said = _judged(("train",), approvals)
    assert action != "proceed"
    assert "schema hash" in said


def test_each_of_the_seven_sources_is_judged() -> None:
    """C.16: all seven are declared, and one left out is refused by name."""
    assert len(SOURCES) == 7
    action, said = _judged((), ALL[1:])
    assert action != "proceed"
    assert SOURCES[0] in said
    decision, said = source_approval.judge(source_approval.observe(()))
    assert decision.action == "proceed", said
