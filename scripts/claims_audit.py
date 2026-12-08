# scripts/claims_audit.py
"""claims:audit -- pillars and assessment claims are credited only with evidence (D.292).

PORTED FROM cs1090a-recsys A.36 at 771684dd. A PILLAR IS CREDITED BY WHAT IT DID, NOT BY A FILE'S
NAME. Each pillar names the contract that defines it, the task that produces it, the proofs that
fail when it breaks, and the run ids of recorded runs in which that task passed. The audit checks
every one: the contract is a file, the task is declared, each proof is a module-level test, and
each run is in the hash-chained ledger, by that task, passing. A ledger whose chain is broken
credits nothing.

A CLAIM IS KEPT WITH ITS VERDICT. Assessment claims stay in the register whatever their fate:
held, partly held, agreed or refuted, each naming the findings that decide it. A credit that a
recorded finding contradicts must be entered as refuted or partly held, and a refutation must
name the finding that refutes it, so a later summary cannot quietly overturn the record.
"""

from __future__ import annotations

import ast
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from library_errors import PreconditionError
from run_ledger import RunRecord, default_ledger, verify
from run_task import declared_tasks
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
REGISTER = ROOT / "contracts" / "claims.toml"
COMMAND = "claims:audit"
SUBJECT = "claims_audit"
POLICY = ROOT / "policies" / "runs" / "claims_audit"
ENTRYPOINT = "data.runs.claims_audit.deny"
USAGE = "usage: mise run run claims:audit (no arguments)"

FindingId = Annotated[str, Field(pattern=r"^C[0-9]+$")]


class Pillar(Contract):
    """A pillar: its contract, the task producing it, its proofs, and runs where it acted."""

    name: str
    contract: str
    task: str
    proofs: tuple[str, ...]
    runs: tuple[str, ...] = ()


class Claim(Contract):
    """An assessment claim and the verdict the register's findings reach on it."""

    id: str
    source: FindingId
    claim: str
    verdict: Literal["held", "partly_held", "agreed", "refuted"]
    decided_by: tuple[FindingId, ...] = Field(min_length=1)
    contradicted_by: tuple[FindingId, ...] = ()


class ClaimsRegister(Contract):
    """claims-register/v1: the pillars and the assessment claims, each with its evidence."""

    contract: Literal["claims-register/v1"] = "claims-register/v1"
    pillars: tuple[Pillar, ...] = ()
    claims: tuple[Claim, ...] = ()


FindingCode = Literal[
    "PILLAR_CONTRACT_MISSING",
    "PILLAR_TASK_UNDECLARED",
    "PILLAR_PROOF_MISSING",
    "PILLAR_WITHOUT_RUN",
    "PILLAR_RUN_NOT_FOUND",
    "PILLAR_RUN_NOT_PASSING",
    "CLAIM_ID_DUPLICATE",
    "CLAIM_CONTRADICTED_CREDIT",
    "CLAIM_REFUTED_WITHOUT_FINDING",
]


class Finding(Contract):
    """One reason the register does not hold, against one pillar or claim."""

    code: FindingCode
    subject: str
    detail: str


class AuditReport(Contract):
    """claims-audit/v1: how much was audited, and every finding; none is the only pass."""

    contract: Literal["claims-audit/v1"] = "claims-audit/v1"
    pillars: int
    claims: int
    findings: tuple[Finding, ...]


def _defines(test_file: Path, name: str) -> bool:
    if not test_file.is_file():
        return False
    tree = ast.parse(test_file.read_text(encoding="utf-8"))
    return any(isinstance(node, ast.FunctionDef) and node.name == name for node in tree.body)


def _pillar_findings(
    pillar: Pillar, root: Path, runs: dict[str, tuple[str, str]], declared: frozenset[str]
) -> list[Finding]:
    found: list[Finding] = []

    def add(code: FindingCode, detail: str) -> None:
        found.append(Finding(code=code, subject=pillar.name, detail=detail))

    if not (root / pillar.contract).is_file():
        add("PILLAR_CONTRACT_MISSING", f"{pillar.contract} is not a file")
    if pillar.task not in declared:
        add("PILLAR_TASK_UNDECLARED", f"{pillar.task} is not a declared task")
    if not pillar.proofs:
        add("PILLAR_PROOF_MISSING", "no proof is named")
    for proof in pillar.proofs:
        path, _, name = proof.partition("::")
        if not _defines(root / path, name):
            add("PILLAR_PROOF_MISSING", f"{proof} is not defined")
    if not pillar.runs:
        add("PILLAR_WITHOUT_RUN", "no recorded run shows it acting")
    for run_id in pillar.runs:
        if run_id not in runs:
            add("PILLAR_RUN_NOT_FOUND", f"run {run_id} is not in the ledger")
        elif runs[run_id] != (pillar.task, "pass"):
            add("PILLAR_RUN_NOT_PASSING", f"run {run_id} was {runs[run_id]}")
    return found


def _claim_findings(claim: Claim) -> list[Finding]:
    if claim.verdict in ("held", "agreed") and claim.contradicted_by:
        detail = "credited although contradicted by " + ", ".join(claim.contradicted_by)
        return [Finding(code="CLAIM_CONTRADICTED_CREDIT", subject=claim.id, detail=detail)]
    if claim.verdict == "refuted" and not claim.contradicted_by:
        detail = "refuted without naming the finding that refutes it"
        return [Finding(code="CLAIM_REFUTED_WITHOUT_FINDING", subject=claim.id, detail=detail)]
    return []


def audit(
    register: ClaimsRegister,
    root: Path,
    runs: dict[str, tuple[str, str]],
    declared: frozenset[str],
) -> list[Finding]:
    """Every finding against the register; an empty list is the only passing audit."""
    found: list[Finding] = []
    for pillar in register.pillars:
        found += _pillar_findings(pillar, root, runs, declared)
    seen: set[str] = set()
    for claim in register.claims:
        if claim.id in seen:
            found.append(Finding(code="CLAIM_ID_DUPLICATE", subject=claim.id, detail="id reused"))
        seen.add(claim.id)
        found += _claim_findings(claim)
    return found


def _ledger_runs(path: Path) -> dict[str, tuple[str, str]]:
    """Every recorded run's task and verdict, from a ledger whose chain holds."""
    chain = verify(path)
    if not chain.intact:
        message = f"the ledger chain breaks at record {chain.broken_at}; nothing is credited"
        remedy = "Run runs:verify, and restore the ledger before crediting anything from it."
        raise PreconditionError(message, remediation=remedy, tool="run_ledger")
    runs: dict[str, tuple[str, str]] = {}
    if not path.exists():
        return runs
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            record = RunRecord.model_validate_json(line)
            runs[record.run_id] = (record.task, record.verdict)
    return runs


def load(path: Path = REGISTER) -> ClaimsRegister:
    """The register, validated."""
    return from_document(ClaimsRegister, tomllib.loads(path.read_text(encoding="utf-8")))


def _report(register: ClaimsRegister, runs: dict[str, tuple[str, str]]) -> AuditReport:
    """The audit of the register against the ledger's runs and the declared tasks."""
    found = audit(register, ROOT, runs, declared_tasks())
    return AuditReport(
        pillars=len(register.pillars), claims=len(register.claims), findings=tuple(found)
    )


def main(argv: Sequence[str] | None = None) -> int:
    """claims:audit -- every pillar and claim credited with its evidence, judged by the spine."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage_invalid", USAGE, {}))
    try:
        register = load()
        runs = _ledger_runs(default_ledger())
    except PreconditionError as refused:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, str(refused))
        return enforce(announce(COMMAND, stopped, "claims_unreadable", str(refused), {}))
    report = _report(register, runs)
    data: dict[str, object] = report.model_dump(mode="json")
    found = evaluate(report, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "claims_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = f"{report.pillars} pillar(s), {report.claims} claim(s), each credited with evidence"
    return enforce(announce(COMMAND, decision, "claims_audited", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
