# scripts/retry_recovery.py
"""Enforce OPS-004's pair: injected failures repair to a clean run (F.35).

A failure is injected before and after every write, a repaired run ends equal to a clean run, no
batch shows COMPLETE before its writes finish, and a retry compares the staged and final
checksums and the bronze count rather than trusting the state row. A record breaking any of
these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "retry_recovery"
POLICY = ROOT / "policies" / "runs" / "retry_recovery"
ENTRYPOINT = "data.runs.retry_recovery.deny"
RECOVERY = "contracts/retry-recovery.toml"
COMMAND = "retry-recovery:gate"


class RetryRecovery(Contract):
    """The committed fault-injection and retry record."""

    CONTRACT_ID: ClassVar[str] = "retry-recovery/v1"
    contract: Literal["retry-recovery/v1"]
    writes: list[str]
    injected_before: list[str]
    injected_after: list[str]
    ends_equal_clean_run: bool = Field(strict=True)
    complete_before_writes: bool = Field(strict=True)
    retry_compares: list[str]
    retry_trusts_state_row: bool = Field(strict=True)


class RetryRecoveryCheck(Contract):
    """The recovery record, as the policy reads it."""

    writes: list[str]
    injected_before: list[str]
    injected_after: list[str]
    ends_equal_clean_run: bool
    complete_before_writes: bool
    retry_compares: list[str]
    retry_trusts_state_row: bool


def observe(root: Path = ROOT) -> RetryRecoveryCheck:
    """Read the record, validated at the boundary."""
    declared = from_document(
        RetryRecovery, tomllib.loads((root / RECOVERY).read_text(encoding="utf-8"))
    )
    return RetryRecoveryCheck(
        writes=declared.writes,
        injected_before=declared.injected_before,
        injected_after=declared.injected_after,
        ends_equal_clean_run=declared.ends_equal_clean_run,
        complete_before_writes=declared.complete_before_writes,
        retry_compares=declared.retry_compares,
        retry_trusts_state_row=declared.retry_trusts_state_row,
    )


def judge(observed: RetryRecoveryCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RetryRecoveryCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "recovery_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the recovery record, refusing one that cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{RECOVERY} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "recovery_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "every injected failure repairs to a clean run and retries verify what they skip"
    return enforce(announce(COMMAND, decision, "recovery_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
