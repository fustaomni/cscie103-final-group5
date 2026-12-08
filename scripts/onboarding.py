# scripts/onboarding.py
"""A role's machine runs the project toolchain (A.23).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is contracts/onboarding.toml:
each record names a role, its platform, its nix:contract outcome and that run's id.
onboarding/v1 validates the shape; runs.onboarding decides.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "onboarding"
POLICY = ROOT / "policies" / "runs" / "onboarding"
ENTRYPOINT = "data.runs.onboarding.deny"
RECORDS = "contracts/onboarding.toml"
TEAM = "contracts/team.toml"
FLAKE = "flake.nix"
COMMAND = "onboarding:gate"
SYSTEMS = re.compile(r"systems = \[([^\]]*)\]")
QUOTED = re.compile(r'"([^"]+)"')


class Onboarded(Contract):
    """One role's machine, as its nix:contract run left it."""

    role: str
    platform: str
    outcome: str
    run_id: str


class Onboarding(Contract):
    """onboarding/v1: every role recorded onboarded."""

    CONTRACT_ID: ClassVar[str] = "onboarding/v1"
    contract: Literal["onboarding/v1"] = "onboarding/v1"
    records: tuple[Onboarded, ...]
    roles: tuple[str, ...] = ()
    systems: tuple[str, ...] = ()


class _Member(Reading):
    role: str


class _Team(Reading):
    roles: tuple[_Member, ...]


def observe(root: Path = ROOT) -> Onboarding:
    """The records beside every team role and every flake system, validated at the boundary."""
    text = (root / RECORDS).read_text(encoding="utf-8")
    declared = from_document(Onboarding, tomllib.loads(text))
    team = from_document(_Team, tomllib.loads((root / TEAM).read_text(encoding="utf-8")))
    found = SYSTEMS.search((root / FLAKE).read_text(encoding="utf-8"))
    systems = tuple(QUOTED.findall(found.group(1))) if found is not None else ()
    roles = tuple(member.role for member in team.roles)
    if not roles or not systems:
        raise ValueError(f"{TEAM} names no role or {FLAKE} declares no system")
    return declared.model_copy(update={"roles": roles, "systems": systems})


def judge(observed: Onboarding) -> tuple[Decision, str]:
    """runs.onboarding's decision over the recorded machines."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, Onboarding, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "onboarding_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """The onboarding gate: every role recorded on every system, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{RECORDS}, {TEAM} or {FLAKE} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "onboarding_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{len(observed.roles)} roles onboarded on {len(observed.systems)} systems"
    return enforce(announce(COMMAND, decision, "onboarding_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
