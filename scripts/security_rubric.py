# scripts/security_rubric.py
"""Enforce SEC-007's pair: the rubric claims the verdict its six properties give (D.22).

Each property is UNCOLLECTED, VERIFIED or FALSE. Any FALSE gives FAIL; workspace-local groups
give PARTIAL; six VERIFIED properties over account groups give COMPLETE; anything else is NOT YET
VERIFIED. A rubric claiming another verdict, granting groups other than those whose membership
was tested, or read by fewer than two users is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "security_rubric"
POLICY = ROOT / "policies" / "runs" / "security_rubric"
ENTRYPOINT = "data.runs.security_rubric.deny"
RUBRIC = "contracts/security-rubric.toml"
COMMAND = "security-rubric:gate"


class Properties(Contract):
    """The six rubric properties, each UNCOLLECTED, VERIFIED or FALSE."""

    groups_exist: str = Field(min_length=1, strict=True)
    membership: str = Field(min_length=1, strict=True)
    privileges: str = Field(min_length=1, strict=True)
    authorized_rows: str = Field(min_length=1, strict=True)
    nothing_else: str = Field(min_length=1, strict=True)
    dashboard: str = Field(min_length=1, strict=True)


class SecurityRubric(Contract):
    """The committed rubric: its claimed verdict, the groups, the users and the properties."""

    CONTRACT_ID: ClassVar[str] = "security-rubric/v1"
    contract: Literal["security-rubric/v1"]
    claimed: str = Field(min_length=1)
    group_kind: str = Field(min_length=1)
    grantees: list[str]
    member_groups: list[str]
    tested_users: list[str]
    properties: Properties


class SecurityRubricCheck(Contract):
    """The rubric, as the policy reads it."""

    claimed: str
    group_kind: str
    grantees: list[str]
    member_groups: list[str]
    tested_users: list[str]
    properties: Properties


def observe(root: Path = ROOT) -> SecurityRubricCheck:
    """Read the rubric, validated at the boundary."""
    declared = from_document(
        SecurityRubric, tomllib.loads((root / RUBRIC).read_text(encoding="utf-8"))
    )
    return SecurityRubricCheck(
        claimed=declared.claimed,
        group_kind=declared.group_kind,
        grantees=declared.grantees,
        member_groups=declared.member_groups,
        tested_users=declared.tested_users,
        properties=declared.properties,
    )


def judge(observed: SecurityRubricCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SecurityRubricCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "rubric_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the rubric, refusing one that cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{RUBRIC} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "rubric_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the rubric claims the verdict its properties give"
    return enforce(announce(COMMAND, decision, "rubric_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
