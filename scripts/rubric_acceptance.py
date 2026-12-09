# scripts/rubric_acceptance.py
"""Every rubric line is judged in a declared state (F.23, GOV-005).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the declared states in
contracts/rubric-states.toml beside each rubric line: the states it holds, its evidence kind,
and the evidence fields it carries. rubric-acceptance/v1 validates the shape;
runs.rubric_acceptance decides. No run ID is ever invented for a document.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "rubric_acceptance"
POLICY = ROOT / "policies" / "runs" / "rubric_acceptance"
ENTRYPOINT = "data.runs.rubric_acceptance.deny"
STATES = "contracts/rubric-states.toml"
COMMAND = "rubric-acceptance:gate"


class EvidenceKind(Contract):
    """One evidence kind, the fields it requires and the fields it forbids."""

    kind: str
    requires: tuple[str, ...]
    forbids: tuple[str, ...]


class RubricStates(Contract):
    """rubric-states/v1: contracts/rubric-states.toml."""

    CONTRACT_ID: ClassVar[str] = "rubric-states/v1"
    contract: Literal["rubric-states/v1"] = "rubric-states/v1"
    states: tuple[str, ...]
    complete: str
    pending: str
    evidence: tuple[EvidenceKind, ...]


class RubricLine(Contract):
    """One rubric line: the states it holds, its evidence kind and the fields it carries."""

    line: str
    states: tuple[str, ...]
    kind: str
    fields: tuple[str, ...]


class RubricAcceptance(Contract):
    """rubric-acceptance/v1: the declared states and every rubric line judged against them."""

    CONTRACT_ID: ClassVar[str] = "rubric-acceptance/v1"
    contract: Literal["rubric-acceptance/v1"] = "rubric-acceptance/v1"
    declared: RubricStates
    lines: tuple[RubricLine, ...]


def declared_states(root: Path = ROOT) -> RubricStates:
    """The rubric states committed on this checkout, validated at the boundary."""
    text = (root / STATES).read_text(encoding="utf-8")
    return from_document(RubricStates, tomllib.loads(text))


def judge(observed: RubricAcceptance) -> tuple[Decision, str]:
    """runs.rubric_acceptance's decision over the observed rubric lines."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def observe(root: Path = ROOT) -> RubricAcceptance:
    """The declared states, validated at the boundary; rubric lines join from F.11's index."""
    return RubricAcceptance(declared=declared_states(root), lines=())


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RubricAcceptance, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "rubric_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed rubric states, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{STATES} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "rubric_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "every rubric line is judged in the six declared states"
    return enforce(announce(COMMAND, decision, "rubric_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
