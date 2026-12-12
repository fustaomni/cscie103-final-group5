# scripts/row_filter.py
"""Enforce SEC-002's pair: the county row filter, asked of its declaration and body (D.17).

The declaration names the filter function, its parameter and column types, the column it filters
on, the tables that carry it, its body file and its contract version: the SHA-256 of the approved
body. Types that disagree, another column, an unfiltered report_published, or a body changed
without a new version are refused before merge, so the published report is never widened.
"""

import hashlib
import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "row_filter"
POLICY = ROOT / "policies" / "runs" / "row_filter"
ENTRYPOINT = "data.runs.row_filter.deny"
FILTER = "contracts/row-filter.toml"
COMMAND = "row-filter:gate"


class RowFilter(Contract):
    """The committed declaration of the county row filter and the version of its body."""

    CONTRACT_ID: ClassVar[str] = "row-filter/v1"
    contract: Literal["row-filter/v1"]
    function: str = Field(min_length=1)
    parameter_type: str = Field(min_length=1)
    column: str = Field(min_length=1)
    column_type: str = Field(min_length=1)
    tables: list[str] = Field(min_length=1)
    body: str = Field(min_length=1)
    version: str = Field(pattern=r"^[0-9a-f]{64}$")


class RowFilterCheck(Contract):
    """The declaration beside the SHA-256 of the body it names."""

    function: str
    parameter_type: str
    column: str
    column_type: str
    tables: list[str]
    version: str
    digest: str


def observe(root: Path = ROOT) -> RowFilterCheck:
    """Read the declaration, validated at the boundary, and hash the body it names."""
    declared = from_document(RowFilter, tomllib.loads((root / FILTER).read_text(encoding="utf-8")))
    digest = hashlib.sha256((root / declared.body).read_bytes()).hexdigest()
    return RowFilterCheck(
        function=declared.function,
        parameter_type=declared.parameter_type,
        column=declared.column,
        column_type=declared.column_type,
        tables=declared.tables,
        version=declared.version,
        digest=digest,
    )


def judge(observed: RowFilterCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RowFilterCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "filter_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed row filter against its body, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{FILTER} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "filter_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the row filter keeps its approved version on county"
    return enforce(announce(COMMAND, decision, "filter_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
