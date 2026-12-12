# scripts/query_commitment.py
"""Enforce SEC-009: a security result is committed to the query that produced it (D.24).

The declaration fixes how a result commitment is made (timeline, page 21, O): the harness runs
each security query through the Statement Execution API as the test user; at once it writes a
canonical record to the restricted Volume, because warehouse results are dropped and never
fetched later; the record holds statement_id, executed_by, warehouse, tested publication_id,
row-filter policy version and the result rows in a fixed order and typed JSON form, each row
carrying its publication_id; the commitment is SHA-256(salt + canonical record); the shared
level holds the commitment only; the reviewer recomputes it from the restricted record and
checks the statement in query history; and an arbitrary supplied hash is never accepted.
A change that loosens any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "query_commitment"
POLICY = ROOT / "policies" / "runs" / "query_commitment"
ENTRYPOINT = "data.runs.query_commitment.deny"
DECLARATION = "contracts/query-commitment.toml"
COMMAND = "query-commitment:gate"


class QueryCommitment(Contract):
    """The committed declaration of how a security result is bound to its query."""

    CONTRACT_ID: ClassVar[str] = "query-commitment/v1"
    contract: Literal["query-commitment/v1"]
    capture: str = Field(min_length=1)
    record_written: str = Field(min_length=1)
    record_fields: str = Field(min_length=1)
    row_form: str = Field(min_length=1)
    commitment: str = Field(min_length=1)
    shared_level: str = Field(min_length=1)
    review: str = Field(min_length=1)
    supplied_hash: str = Field(min_length=1)


def observe(root: Path = ROOT) -> QueryCommitment:
    """Read the declaration, validated at the boundary."""
    return from_document(
        QueryCommitment,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: QueryCommitment) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, QueryCommitment, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "commitment_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed commitment declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "commitment_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "every security result is committed to the statement that produced it"
    return enforce(announce(COMMAND, decision, "commitment_bound", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
