# scripts/definition_of_done.py
"""Done means owned and evidenced (F.20, GOV-003).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation lists the declared roles
and each plan step with its owner, its backup and whether each done_when entry has evidence
on the ref. definition-of-done/v1 validates the shape; runs.definition_of_done decides.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

import plan_status
from command_outcome import announce
from contract_base import Contract, Reading
from plan_models import (
    Evidence,
    Facts,
    PathEvidence,
    ProofEvidence,
    ReleaseEvidence,
    TaskEvidence,
)
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "definition_of_done"
POLICY = ROOT / "policies" / "runs" / "definition_of_done"
ENTRYPOINT = "data.runs.definition_of_done.deny"
ROLES = "contracts/roles.toml"
COMMAND = "definition-of-done:gate"
# A step's owner and backup live in its title, as "(owner <role>, backup <role>)".
OWNERSHIP = re.compile(r"\(owner ([a-z][a-z-]*), backup ([a-z][a-z-]*)(?:, due [^)]*)?\)")


class EvidencedEntry(Contract):
    """One done_when entry, and whether the ref holds its evidence."""

    entry: str
    evidenced: bool


class OwnedStep(Contract):
    """One plan step with its owner, its backup and its entries."""

    id: str
    owner: str
    backup: str
    done: bool
    entries: tuple[EvidencedEntry, ...]


class DefinitionOfDone(Contract):
    """definition-of-done/v1: the declared roles and every step judged against them."""

    CONTRACT_ID: ClassVar[str] = "definition-of-done/v1"
    contract: Literal["definition-of-done/v1"] = "definition-of-done/v1"
    roles: tuple[str, ...]
    steps: tuple[OwnedStep, ...]


def judge(observed: DefinitionOfDone) -> tuple[Decision, str]:
    """runs.definition_of_done's decision over the observed steps."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


class _Role(Reading):
    id: str = Field(min_length=1)
    title: str = Field(min_length=1)


class _Roles(Reading):
    """contracts/roles.toml: the team roles a step's owner and backup must name."""

    roles: tuple[_Role, ...] = Field(min_length=1)


def _evidenced(entry: Evidence, facts: Facts) -> bool:
    """Whether the ref holds one done_when entry's evidence, read as plan:status reads it."""
    if isinstance(entry, PathEvidence):
        return entry.path in facts.paths
    if isinstance(entry, TaskEvidence):
        return entry.name in facts.tasks
    if isinstance(entry, ProofEvidence):
        return entry.test in facts.proofs
    if isinstance(entry, ReleaseEvidence):
        return entry.tag in facts.tags
    return entry.number in facts.merged_prs or "pr" in facts.blind


def steps_on(root: Path, ref: str = "HEAD") -> tuple[OwnedStep, ...]:
    """Every plan step: its owner and backup, plan:status's own state, and its evidence."""
    observed = plan_status.gather(root, ref)
    decided = plan_status.decide(observed).steps
    owned: list[OwnedStep] = []
    for step in observed.steps:
        found = OWNERSHIP.search(step.title)
        status = decided.get(step.id)
        entries = tuple(
            EvidencedEntry(
                entry=one.model_dump_json(),
                evidenced=_evidenced(one, observed.facts),
            )
            for one in step.done_when
        )
        owned.append(
            OwnedStep(
                id=step.id,
                owner=found.group(1) if found else "",
                backup=found.group(2) if found else "",
                done=status is not None and status.state == "done",
                entries=entries,
            )
        )
    return tuple(owned)


def observe(root: Path = ROOT) -> DefinitionOfDone:
    """The declared roles and every plan step, validated at the boundary."""
    text = (root / ROLES).read_text(encoding="utf-8")
    declared = _Roles.model_validate(tomllib.loads(text))
    roles = tuple(one.id for one in declared.roles)
    return DefinitionOfDone(roles=roles, steps=steps_on(root))


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, DefinitionOfDone, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "done_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge every plan step's owner, backup and evidence, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{ROLES} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "done_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "every done plan step is owned by two declared roles and evidenced on the ref"
    return enforce(announce(COMMAND, decision, "done_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
