# scripts/requirements_matrix.py
"""Every course requirement is gated by what proves it (F.278).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is
contracts/requirements-matrix.toml beside the load-bearing order, the obligation-to-step mapping
and the plan: for each code requirement, the plan steps that prove it before merge and those that
check it against the deployed system; for each requirement that is not code, its artifact and
evidence kind. requirements-coverage/v1 validates the shape; runs.requirements_matrix decides.
"""

from __future__ import annotations

import tomllib
from collections.abc import Iterable
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

import obligation_plan
import plan_files
import rubric_acceptance
from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "requirements_matrix"
POLICY = ROOT / "policies" / "runs" / "requirements_matrix"
ENTRYPOINT = "data.runs.requirements_matrix.deny"
MATRIX = "contracts/requirements-matrix.toml"
ORDER = "contracts/load-bearing-order.toml"
MAPPING = "contracts/obligation-plan.toml"
COMMAND = "requirements-matrix:gate"
PRE = "PRE"
DEPLOYED = ("RUN", "REL")
RUN_ID = "job_run_id"

Mapped = dict[int, list[str]]


class CodeRequirement(Contract):
    """A course requirement the code delivers: one load-bearing obligation."""

    id: str = Field(min_length=1)
    accepted_by: str = Field(min_length=1)


class ArtifactRequirement(Contract):
    """A course requirement that is not code, gated on its artifact alone."""

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    kind: str = Field(min_length=1)
    artifact: str
    accepted_by: str = Field(min_length=1)


class RequirementsDeclared(Contract):
    """requirements-matrix/v1: contracts/requirements-matrix.toml."""

    CONTRACT_ID: ClassVar[str] = "requirements-matrix/v1"
    contract: Literal["requirements-matrix/v1"] = "requirements-matrix/v1"
    code: tuple[CodeRequirement, ...] = Field(min_length=1)
    artifacts: tuple[ArtifactRequirement, ...]


class CodeRow(Contract):
    """One code requirement and the plan steps that prove it, observed against the plan."""

    id: str = Field(min_length=1)
    accepted_by: str
    known: bool
    pre_merge: tuple[str, ...]
    deployed: tuple[str, ...]


class RequirementsMatrix(Contract):
    """requirements-coverage/v1: every requirement and what proves it, judged by the policy."""

    CONTRACT_ID: ClassVar[str] = "requirements-coverage/v1"
    contract: Literal["requirements-coverage/v1"] = "requirements-coverage/v1"
    code: tuple[CodeRow, ...]
    artifacts: tuple[ArtifactRequirement, ...]
    document_kinds: tuple[str, ...]
    unmatrixed: tuple[str, ...]


class _Step(Reading):
    n: int
    c: str
    o: str


class _Order(Reading):
    steps: tuple[_Step, ...]


def _read(root: Path, path: str) -> str:
    return (root / path).read_text(encoding="utf-8")


def declared(root: Path = ROOT) -> RequirementsDeclared:
    """The committed matrix, validated at the boundary."""
    return from_document(RequirementsDeclared, tomllib.loads(_read(root, MATRIX)))


def _planned(numbers: Iterable[int], mapped: Mapped, held: set[str]) -> tuple[str, ...]:
    found = {name for n in numbers for name in mapped.get(n, ()) if name in held}
    return tuple(sorted(found))


def _row(need: CodeRequirement, order: _Order, mapped: Mapped, held: set[str]) -> CodeRow:
    own = [step for step in order.steps if step.c == need.id]
    return CodeRow(
        id=need.id,
        accepted_by=need.accepted_by,
        known=bool(own),
        pre_merge=_planned((step.n for step in own if step.o == PRE), mapped, held),
        deployed=_planned((step.n for step in own if step.o in DEPLOYED), mapped, held),
    )


def observe(root: Path = ROOT) -> RequirementsMatrix:
    """The matrix, the order, the mapping and the plan, each validated at the boundary."""
    matrix = declared(root)
    order = _Order.model_validate(tomllib.loads(_read(root, ORDER)))
    mapping = from_document(obligation_plan.ObligationPlan, tomllib.loads(_read(root, MAPPING)))
    held = {step.id for step in plan_files.read_plan(root).steps}
    mapped: Mapped = {}
    for row in mapping.obligations:
        mapped.setdefault(row.n, []).append(row.step)
    kinds = rubric_acceptance.declared_states(root).evidence
    obligations = {step.c for step in order.steps}
    return RequirementsMatrix(
        code=tuple(_row(need, order, mapped, held) for need in matrix.code),
        artifacts=matrix.artifacts,
        document_kinds=tuple(kind.kind for kind in kinds if RUN_ID in kind.forbids),
        unmatrixed=tuple(sorted(obligations - {need.id for need in matrix.code})),
    )


def judge(observed: RequirementsMatrix) -> tuple[Decision, str]:
    """runs.requirements_matrix's decision over the observed matrix."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RequirementsMatrix, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "requirements_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed requirements matrix, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{MATRIX}, {ORDER} or {MAPPING} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "requirements_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{len(observed.code)} code and {len(observed.artifacts)} artifact requirements gated"
    return enforce(announce(COMMAND, decision, "requirements_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
