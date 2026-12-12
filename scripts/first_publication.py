# scripts/first_publication.py
"""Enforce SEC-003's pair: the first publication is bootstrapped securely (D.18).

The declaration names how report_published is created, empty with its row filter in the same DDL,
the binding checks run before any grant, row_filters, the UDF signature and the grants, what a
bad binding does, fail before any grant, the rows each probe reads after the grant, 0, the state
a new snapshot starts in, NOT_PROBED, and the four states a probed batch ends in (timeline, page
17). A change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "first_publication"
POLICY = ROOT / "policies" / "runs" / "first_publication"
ENTRYPOINT = "data.runs.first_publication.deny"
BOOTSTRAP = "contracts/first-publication.toml"
COMMAND = "first-publication:gate"


class FirstPublication(Contract):
    """The committed declaration of how report_published is first published, securely."""

    CONTRACT_ID: ClassVar[str] = "first-publication/v1"
    contract: Literal["first-publication/v1"]
    table_created: str = Field(min_length=1)
    binding_checks: list[str] = Field(min_length=1)
    binding_failure: str = Field(min_length=1)
    probe_rows_after_grant: int
    initial_state: str = Field(min_length=1)
    security_states: list[str] = Field(min_length=1)


def observe(root: Path = ROOT) -> FirstPublication:
    """Read the declaration, validated at the boundary."""
    return from_document(
        FirstPublication, tomllib.loads((root / BOOTSTRAP).read_text(encoding="utf-8"))
    )


def judge(observed: FirstPublication) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, FirstPublication, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "bootstrap_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed first-publication bootstrap, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{BOOTSTRAP} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "bootstrap_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "report_published is first published with its filter bound and probed, never assumed"
    return enforce(announce(COMMAND, decision, "bootstrap_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
