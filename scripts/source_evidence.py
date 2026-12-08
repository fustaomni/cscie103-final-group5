# scripts/source_evidence.py
"""Enforce SRC-010's pair: each admitted source's evidence chain, asked of its row (C.18).

The declaration names the sources admitted to the seven-source run and the links each needs.
Each must have one row in docs/evidence/sources.csv with every link filled: profile query and
result, approved contract revision and schema hash, join cardinality, 11:00 availability and the
tests that use them. A source with any link missing stays out of the run, so it cannot merge.
"""

import csv
import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "source_evidence"
POLICY = ROOT / "policies" / "runs" / "source_evidence"
ENTRYPOINT = "data.runs.source_evidence.deny"
CHAIN = "contracts/source-evidence.toml"
EVIDENCE = "docs/evidence/sources.csv"
COMMAND = "source-evidence:gate"


class SourceEvidence(Contract):
    """The committed declaration of the admitted sources and the links each one needs."""

    CONTRACT_ID: ClassVar[str] = "source-evidence/v1"
    contract: Literal["source-evidence/v1"]
    sources: list[str]
    links: list[str] = Field(min_length=1)


class SourceChain(Contract):
    """One admitted source: whether it has an evidence row, and which links it lacks."""

    source: str
    present: bool
    missing: list[str]


class SourceEvidenceCheck(Contract):
    """Every admitted source's chain, as the evidence file shows it."""

    sources: list[SourceChain]


def _rows(text: str) -> dict[str, dict[str, str]]:
    """The evidence rows by source, comment lines skipped and absent cells read as empty."""
    lines = [line for line in text.splitlines() if not line.startswith("#")]
    rows: dict[str, dict[str, str]] = {}
    for row in csv.DictReader(lines):
        cells = {str(key): str(value or "").strip() for key, value in row.items() if key}
        rows[cells.get("source", "")] = cells
    return rows


def observe(root: Path = ROOT) -> SourceEvidenceCheck:
    """Read the declaration and the evidence file, the declaration validated at the boundary."""
    declared = from_document(
        SourceEvidence, tomllib.loads((root / CHAIN).read_text(encoding="utf-8"))
    )
    rows = _rows((root / EVIDENCE).read_text(encoding="utf-8"))
    chains: list[SourceChain] = []
    for source in declared.sources:
        row = rows.get(source)
        missing = [] if row is None else [link for link in declared.links if not row.get(link)]
        chains.append(SourceChain(source=source, present=row is not None, missing=missing))
    return SourceEvidenceCheck(sources=chains)


def judge(observed: SourceEvidenceCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SourceEvidenceCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "evidence_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge every admitted source's evidence chain, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{CHAIN} or {EVIDENCE} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "evidence_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "every admitted source has its whole evidence chain"
    return enforce(announce(COMMAND, decision, "evidence_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
