# scripts/genie_benchmarks.py
"""Enforce D.13: the companion Genie answers over report_published, graded on SQL answers.

The declaration fixes what the Genie generated from the published dashboard reads and how it is
graded: report_published only, so it inherits the grants and the row filter; three benchmark
questions or more, each with the SQL whose result set is its correct answer; and the accuracy
every benchmark run must meet. A change that loosens any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "genie_benchmarks"
POLICY = ROOT / "policies" / "runs" / "genie_benchmarks"
ENTRYPOINT = "data.runs.genie_benchmarks.deny"
DECLARATION = "contracts/genie-benchmarks.toml"
COMMAND = "genie-benchmarks:gate"


class Benchmark(Contract):
    """One benchmark question and the SQL whose result set is its correct answer."""

    question: str = Field(min_length=1)
    sql_answer: str = Field(min_length=1)


class GenieBenchmarks(Contract):
    """The committed declaration of what the companion Genie reads and how it is graded."""

    CONTRACT_ID: ClassVar[str] = "genie-benchmarks/v1"
    contract: Literal["genie-benchmarks/v1"]
    reads: str = Field(min_length=1)
    grading: str = Field(min_length=1)
    accuracy_threshold: float
    benchmarks: list[Benchmark] = Field(min_length=1)


def observe(root: Path = ROOT) -> GenieBenchmarks:
    """Read the declaration, validated at the boundary."""
    return from_document(
        GenieBenchmarks,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: GenieBenchmarks) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, GenieBenchmarks, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "benchmarks_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed benchmark declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "benchmarks_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the companion Genie reads report_published and is graded on SQL answers"
    return enforce(announce(COMMAND, decision, "benchmarks_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
