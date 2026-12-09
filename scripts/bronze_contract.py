# scripts/bronze_contract.py
"""Enforce ING-005's pair: bronze is append-only and refuses rescued data (B.23).

Bronze is append-only, reads in PERMISSIVE mode, rescues into _rescued_data, refuses new
columns, reads only the monitored Volume, and refuses a batch whose rescued column is not
null. A declaration breaking any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "bronze_contract"
POLICY = ROOT / "policies" / "runs" / "bronze_contract"
ENTRYPOINT = "data.runs.bronze_contract.deny"
BRONZE = "contracts/bronze-contract.toml"
COMMAND = "bronze-contract:gate"


class BronzeContract(Contract):
    """The committed declaration of how bronze is written."""

    CONTRACT_ID: ClassVar[str] = "bronze-contract/v1"
    contract: Literal["bronze-contract/v1"]
    append_only: bool = Field(strict=True)
    mode: str = Field(min_length=1)
    rescued_data_column: str = Field(min_length=1)
    schema_evolution: str = Field(min_length=1)
    source: str = Field(min_length=1)
    rescued_must_be_null: bool = Field(strict=True)


class BronzeContractCheck(Contract):
    """The bronze declaration, as the policy reads it."""

    append_only: bool
    mode: str
    rescued_data_column: str
    schema_evolution: str
    source: str
    rescued_must_be_null: bool


def observe(root: Path = ROOT) -> BronzeContractCheck:
    """Read the declaration, validated at the boundary."""
    declared = from_document(
        BronzeContract, tomllib.loads((root / BRONZE).read_text(encoding="utf-8"))
    )
    return BronzeContractCheck(
        append_only=declared.append_only,
        mode=declared.mode,
        rescued_data_column=declared.rescued_data_column,
        schema_evolution=declared.schema_evolution,
        source=declared.source,
        rescued_must_be_null=declared.rescued_must_be_null,
    )


def judge(observed: BronzeContractCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, BronzeContractCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "bronze_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the bronze declaration, refusing one that cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{BRONZE} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "bronze_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "bronze is append-only and refuses any batch with rescued data"
    return enforce(announce(COMMAND, decision, "bronze_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
