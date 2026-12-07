# scripts/obligation_plan.py
"""Enforce F.27: every obligation of the load-bearing order is a plan step.

contracts/obligation-plan.toml maps each numbered obligation of contracts/load-bearing-order.toml
to the plan step that delivers it; obligation-plan/v1 validates the mapping at the boundary. The
coverage is then observed against context/plan.toml: per obligation, the steps it maps to, those
the plan does not hold, and those whose title names another obligation (a title carrying
"(<contract> <stage>, load-bearing step <n>)" must name this one). runs.obligation_plan decides:
an obligation no step names, a mapped step the plan does not hold, a step that names another
obligation, a mapping row for an obligation the order lacks, and an empty order are refused.

BOTH WAYS (F.152). A step whose title names an obligation is mapped to it, or it is refused, so
the plan cannot claim an obligation the mapping and the tally never count. The plan is read once,
as project-plan/v1 through plan_files.read_plan, the reading every other plan reader uses.
"""

import re
import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

import plan_files
from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "obligation_plan"
POLICY = ROOT / "policies" / "runs" / "obligation_plan"
ENTRYPOINT = "data.runs.obligation_plan.deny"
DECLARATION = "contracts/obligation-plan.toml"
ORDER = "contracts/load-bearing-order.toml"
PLAN = "context/plan.toml"
COMMAND = "obligation-plan:gate"
TAG = re.compile(r"\(([A-Z]+-\d{3}) (PRE|RUN|REL), load-bearing step (\d+)\)")


class Mapped(Contract):
    """One mapping row: a numbered obligation and the step that delivers it."""

    n: int = Field(ge=1)
    step: str = Field(min_length=1)


class ObligationPlan(Contract):
    """The committed obligation-to-step mapping."""

    CONTRACT_ID: ClassVar[str] = "obligation-plan/v1"
    contract: Literal["obligation-plan/v1"]
    obligations: tuple[Mapped, ...] = Field(min_length=1)


class Obligation(Contract):
    """One obligation of the order, the steps mapped to it, and what the plan says of them."""

    n: int = Field(ge=1)
    contract: str = Field(min_length=1)
    stage: str = Field(min_length=1)
    steps: tuple[str, ...]
    absent: tuple[str, ...]
    mislabeled: tuple[str, ...]


class ObligationCoverage(Contract):
    """The mapping observed against the order and the plan, judged by runs.obligation_plan."""

    CONTRACT_ID: ClassVar[str] = "obligation-coverage/v2"
    contract: Literal["obligation-coverage/v2"] = "obligation-coverage/v2"
    obligations: tuple[Obligation, ...]
    strays: tuple[int, ...]
    untraced: tuple[str, ...]


class _OrderStep(Reading):
    n: int
    c: str
    o: str


class _Order(Reading):
    steps: tuple[_OrderStep, ...]


def _read(root: Path, path: str) -> str:
    return (root / path).read_text(encoding="utf-8")


def _names_other(title: str, step: _OrderStep) -> bool:
    found = TAG.search(title)
    return found is not None and found.groups() != (step.c, step.o, str(step.n))


def _untraced(titles: dict[str, str], named: set[tuple[int, str]]) -> tuple[str, ...]:
    """Steps whose title names an obligation the mapping does not map to them (F.152)."""
    found = ((sid, TAG.search(title)) for sid, title in titles.items())
    return tuple(sid for sid, tag in found if tag and (int(tag[3]), sid) not in named)


def _cover(step: _OrderStep, mapped: dict[int, list[str]], titles: dict[str, str]) -> Obligation:
    named = tuple(mapped.get(step.n, ()))
    return Obligation(
        n=step.n,
        contract=step.c,
        stage=step.o,
        steps=named,
        absent=tuple(name for name in named if name not in titles),
        mislabeled=tuple(name for name in named if _names_other(titles.get(name, ""), step)),
    )


def observe(root: Path = ROOT) -> ObligationCoverage:
    """Read the mapping, validated at the boundary, and observe it against the order and plan."""
    declared = from_document(ObligationPlan, tomllib.loads(_read(root, DECLARATION)))
    order = _Order.model_validate(tomllib.loads(_read(root, ORDER)))
    titles = {step.id: step.title for step in plan_files.read_plan(root).steps}
    mapped: dict[int, list[str]] = {}
    for row in declared.obligations:
        mapped.setdefault(row.n, []).append(row.step)
    obligations = tuple(_cover(step, mapped, titles) for step in order.steps)
    strays = tuple(sorted(set(mapped) - {step.n for step in order.steps}))
    named = {(row.n, row.step) for row in declared.obligations}
    untraced = _untraced(titles, named)
    return ObligationCoverage(obligations=obligations, strays=strays, untraced=untraced)


def judge(observed: ObligationCoverage) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ObligationCoverage, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "obligation_plan_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed obligation-to-step mapping, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION}, {ORDER} or {PLAN} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "obligation_plan_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"all {len(observed.obligations)} obligations are planned by steps the plan holds"
    return enforce(announce(COMMAND, decision, "obligation_plan_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
