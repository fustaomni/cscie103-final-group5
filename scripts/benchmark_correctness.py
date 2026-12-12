# scripts/benchmark_correctness.py
"""Enforce OPS-005: measured benchmark correctness, then speed (F.36).

The declaration names the four layouts, the order (a correctness gate before any timing), how
results compare (exact for keys, multiplicities, integers and decimals; doubles within a
declared relative tolerance), that a layout whose result differs is failed and never ranked,
and how timing is taken: one cold and five warm runs, median, result cache off, every copy
fingerprint-equal to its source, projections labelled (timeline, page 10). A change that
loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "benchmark_correctness"
POLICY = ROOT / "policies" / "runs" / "benchmark_correctness"
ENTRYPOINT = "data.runs.benchmark_correctness.deny"
DECLARATION = "contracts/benchmark-correctness.toml"
COMMAND = "benchmark-correctness:gate"


class BenchmarkCorrectness(Contract):
    """The committed declaration of how layouts are compared, then timed."""

    CONTRACT_ID: ClassVar[str] = "benchmark-correctness/v1"
    contract: Literal["benchmark-correctness/v1"]
    layouts: int = Field(gt=0)
    order: str = Field(min_length=1)
    exact_compare: str = Field(min_length=1)
    double_tolerance: str = Field(min_length=1)
    failed_layout: str = Field(min_length=1)
    runs: str = Field(min_length=1)
    result_cache: str = Field(min_length=1)
    copies: str = Field(min_length=1)
    projections: str = Field(min_length=1)


def observe(root: Path = ROOT) -> BenchmarkCorrectness:
    """Read the declaration, validated at the boundary."""
    return from_document(
        BenchmarkCorrectness,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: BenchmarkCorrectness) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, BenchmarkCorrectness, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "benchmark_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed benchmark declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "benchmark_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "correct first, then fast; a wrong layout is never ranked"
    return enforce(announce(COMMAND, decision, "benchmark_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
