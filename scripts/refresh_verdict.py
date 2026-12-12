# scripts/refresh_verdict.py
"""Enforce BI-006: the daily refresh verdict and the recovery verdict, never folded (D.30).

The declaration fixes how each refresh cycle is judged (timeline, page 21, N): DAILY_REFRESH and
RECOVERY are two verdicts, never folded into one; ON_TIME means both viewers are fresh by the
11:30 PM refresh; a late viewer counts as RECOVERED_LATE only after a successful 06:30 catch-up;
a schedule is only an attempt, never evidence of a refresh; published_at and the deadlines are
never rewritten; and the BI item passes only with data, security and refresh accepted on the
three unattended runs. A change that loosens any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "refresh_verdict"
POLICY = ROOT / "policies" / "runs" / "refresh_verdict"
ENTRYPOINT = "data.runs.refresh_verdict.deny"
DECLARATION = "contracts/refresh-verdict.toml"
COMMAND = "refresh-verdict:gate"


class RefreshVerdict(Contract):
    """The committed declaration of the daily refresh and recovery verdicts."""

    CONTRACT_ID: ClassVar[str] = "refresh-verdict/v1"
    contract: Literal["refresh-verdict/v1"]
    verdicts: str = Field(min_length=1)
    on_time: str = Field(min_length=1)
    late_recovery: str = Field(min_length=1)
    schedule: str = Field(min_length=1)
    timestamps: str = Field(min_length=1)
    acceptance: str = Field(min_length=1)


def observe(root: Path = ROOT) -> RefreshVerdict:
    """Read the declaration, validated at the boundary."""
    return from_document(
        RefreshVerdict,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: RefreshVerdict) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RefreshVerdict, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "refresh_verdict_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed refresh-verdict declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "refresh_verdict_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "daily refresh and recovery judged apart, deadlines never rewritten"
    return enforce(announce(COMMAND, decision, "refresh_verdict_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
