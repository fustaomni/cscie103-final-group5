# scripts/architecture_diagram.py
"""Enforce REL-003: the architecture diagram and ERD match the built system (F.43).

The declaration names the diagram's flow (sources to dashboard through every layer), where it is
drawn from (the built system), what it must show (the Job DAG and its failure path, the gold-star
ERD with PK and FK, measured numbers with projections labelled), and how it is checked (against
Unity Catalog lineage, and by a reader outside data engineering) (timeline, page 11). A change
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
SUBJECT = "architecture_diagram"
POLICY = ROOT / "policies" / "runs" / "architecture_diagram"
ENTRYPOINT = "data.runs.architecture_diagram.deny"
DECLARATION = "contracts/architecture-diagram.toml"
COMMAND = "architecture-diagram:gate"


class ArchitectureDiagram(Contract):
    """The committed declaration of what the architecture diagram shows and how it is checked."""

    CONTRACT_ID: ClassVar[str] = "architecture-diagram/v1"
    contract: Literal["architecture-diagram/v1"]
    flow: list[str] = Field(min_length=1)
    drawn_from: str = Field(min_length=1)
    job_dag: str = Field(min_length=1)
    erd: str = Field(min_length=1)
    numbers: str = Field(min_length=1)
    lineage_check: str = Field(min_length=1)
    reader_test: str = Field(min_length=1)


def observe(root: Path = ROOT) -> ArchitectureDiagram:
    """Read the declaration, validated at the boundary."""
    return from_document(
        ArchitectureDiagram,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: ArchitectureDiagram) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ArchitectureDiagram, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "diagram_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed diagram declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "diagram_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the diagram shows the system as built, checked against lineage"
    return enforce(announce(COMMAND, decision, "diagram_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
