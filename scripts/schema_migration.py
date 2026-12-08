# scripts/schema_migration.py
"""Enforce SLV-007's pair: every schema change is a backward-compatible migration (B.32).

The declaration names the only change allowed, adding a nullable column, the crash it must survive,
after ALTER TABLE and before the new reader deploys, what the old reader writes meanwhile, its
declared columns, the checkpoint the new reader deploys on, the same one, the business state that
must follow, equal to a clean run, and the reruns that prove it (timeline, page 18 E). A change
that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "schema_migration"
POLICY = ROOT / "policies" / "runs" / "schema_migration"
ENTRYPOINT = "data.runs.schema_migration.deny"
MIGRATION = "contracts/schema-migration.toml"
COMMAND = "schema-migration:gate"


class SchemaMigration(Contract):
    """The committed declaration of how a schema change reaches silver without breaking a run."""

    CONTRACT_ID: ClassVar[str] = "schema-migration/v1"
    contract: Literal["schema-migration/v1"]
    change: str = Field(min_length=1)
    nullability: str = Field(min_length=1)
    crash_point: str = Field(min_length=1)
    old_reader: str = Field(min_length=1)
    checkpoint: str = Field(min_length=1)
    business_state: str = Field(min_length=1)
    reruns: list[str] = Field(min_length=1)


def observe(root: Path = ROOT) -> SchemaMigration:
    """Read the declaration, validated at the boundary."""
    return from_document(
        SchemaMigration, tomllib.loads((root / MIGRATION).read_text(encoding="utf-8"))
    )


def judge(observed: SchemaMigration) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SchemaMigration, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "migration_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed schema migration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{MIGRATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "migration_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "every schema change is a nullable addition that survives a mid-migration crash"
    return enforce(announce(COMMAND, decision, "migration_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
