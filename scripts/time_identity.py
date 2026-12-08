# scripts/time_identity.py
"""Enforce SRC-009's pair: the committed time identity asked of Europe/Tallinn itself (C.17).

The declaration names the zone silver converts with, how the repeated autumn hour is resolved
and the clock-change days with the local hours each has. Every declared day is counted from the
zone database, so a misstated day, another zone, a repeated hour resolved without a proven rule
or a declaration with no autumn day is refused before merge, never assumed.
"""

import datetime as dt
import tomllib
from pathlib import Path
from typing import ClassVar, Literal
from zoneinfo import ZoneInfo

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "time_identity"
POLICY = ROOT / "policies" / "runs" / "time_identity"
ENTRYPOINT = "data.runs.time_identity.deny"
IDENTITY = "contracts/time-identity.toml"
SOURCE_ZONE = "Europe/Tallinn"
COMMAND = "time-identity:gate"


class ChangeDay(Contract):
    """One clock-change day and the local hours it is declared to have."""

    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    hours: int = Field(ge=1, strict=True)


class TimeIdentity(Contract):
    """The committed declaration of how source hours become UTC hours."""

    CONTRACT_ID: ClassVar[str] = "time-identity/v1"
    contract: Literal["time-identity/v1"]
    zone: str = Field(min_length=1)
    ambiguous: str = Field(min_length=1)
    days: list[ChangeDay] = Field(min_length=1)


class CountedDay(Contract):
    """A declared day beside the hours Europe/Tallinn counts for it."""

    date: str
    declared: int
    counted: int
    autumn: bool


class TimeIdentityCheck(Contract):
    """The declaration beside what the zone database says of each declared day."""

    zone: str
    ambiguous: str
    days: list[CountedDay]


def _hours(day: str) -> int:
    """Local hours in the day: the UTC length from its midnight to the next."""
    zone = ZoneInfo(SOURCE_ZONE)
    first = dt.date.fromisoformat(day)
    start = dt.datetime.combine(first, dt.time(), tzinfo=zone).astimezone(dt.UTC)
    after = first + dt.timedelta(days=1)
    end = dt.datetime.combine(after, dt.time(), tzinfo=zone).astimezone(dt.UTC)
    return int((end - start).total_seconds() // 3600)


def observe(root: Path = ROOT) -> TimeIdentityCheck:
    """Read the declaration, validated at the boundary, and count each of its days."""
    declared = from_document(
        TimeIdentity, tomllib.loads((root / IDENTITY).read_text(encoding="utf-8"))
    )
    days = [
        CountedDay(date=day.date, declared=day.hours, counted=hours, autumn=hours > 24)
        for day, hours in ((day, _hours(day.date)) for day in declared.days)
    ]
    return TimeIdentityCheck(zone=declared.zone, ambiguous=declared.ambiguous, days=days)


def judge(observed: TimeIdentityCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, TimeIdentityCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "identity_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed time identity against the zone database, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{IDENTITY} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "identity_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"every declared day keeps its {SOURCE_ZONE} hours and the repeated hour is flagged"
    return enforce(announce(COMMAND, decision, "identity_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
