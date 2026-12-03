# scripts/load_bearing_order.py
"""load-bearing:order -- every obligation scheduled after what it needs (F.18).

contracts/load-bearing-order.toml schedules the PRE, RUN and REL obligation of each registry
contract, each step naming the obligations it needs first. The observation records every step
with where each prerequisite is first scheduled; runs.load_bearing_order decides.
"""

from __future__ import annotations

import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "load-bearing:order"
SUBJECT = "load_bearing_order"
POLICY = ROOT / "policies" / "runs" / "load_bearing_order"
ENTRYPOINT = "data.runs.load_bearing_order.deny"
USAGE = "usage: load_bearing_order.main() takes no arguments"
ORDER = Path("contracts") / "load-bearing-order.toml"

Obligation = Literal["PRE", "RUN", "REL"]


class _Stage(Contract):
    """One stage: the obligation it schedules and its first and last step."""

    name: str = Field(min_length=1)
    obligation: Obligation
    first: int = Field(ge=1)
    last: int = Field(ge=1)


class _Registered(Contract):
    """One registry contract the order schedules."""

    id: str = Field(min_length=1)
    reg: int = Field(ge=1)
    title: str = Field(min_length=1)


class _Step(Contract):
    """One scheduled obligation and the obligations it needs first."""

    n: int = Field(ge=1)
    c: str = Field(min_length=1)
    o: Obligation
    pre: tuple[str, ...]


class _Order(Contract):
    """contracts/load-bearing-order.toml: load-bearing-order/v1."""

    contract: Literal["load-bearing-order/v1"]
    stages: tuple[_Stage, ...] = Field(min_length=1)
    contracts: tuple[_Registered, ...] = Field(min_length=1)
    steps: tuple[_Step, ...] = Field(min_length=1)


class PrerequisiteEvidence(Contract):
    """One obligation a step needs, and the step that first schedules it, if any."""

    key: str
    scheduled_at: int | None


class StepEvidence(Contract):
    """One scheduled step as observed, with each of its prerequisites."""

    n: int
    key: str
    prerequisites: tuple[PrerequisiteEvidence, ...]


class LoadBearingOrder(Contract):
    """load-bearing-order-evidence/v1: every contract and every step as scheduled."""

    CONTRACT_ID: ClassVar[str] = "load-bearing-order-evidence/v1"

    contract: Literal["load-bearing-order-evidence/v1"] = "load-bearing-order-evidence/v1"
    contracts: tuple[str, ...]
    steps: tuple[StepEvidence, ...]


def _key(step: _Step) -> str:
    """The obligation a step schedules, as its prerequisites name it."""
    return f"{step.c}:{step.o}"


def _needed(text: str) -> str:
    """A prerequisite's obligation, its unlisted-edge mark removed."""
    return text.removesuffix("*")


def observe(root: Path) -> LoadBearingOrder:
    """Every scheduled step and where each of its prerequisites is first scheduled."""
    text = (root / ORDER).read_text(encoding="utf-8")
    declared = from_document(_Order, tomllib.loads(text))
    first: dict[str, int] = {}
    for step in sorted(declared.steps, key=lambda one: one.n):
        first.setdefault(_key(step), step.n)
    steps = tuple(
        StepEvidence(
            n=step.n,
            key=_key(step),
            prerequisites=tuple(
                PrerequisiteEvidence(key=_needed(need), scheduled_at=first.get(_needed(need)))
                for need in step.pre
            ),
        )
        for step in declared.steps
    )
    return LoadBearingOrder(contracts=tuple(one.id for one in declared.contracts), steps=steps)


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT) -> int:
    """load-bearing:order: observed, judged by runs.load_bearing_order, reported in one pass."""
    if list(argv or []):
        rejected = schema_verdict(SUBJECT, LoadBearingOrder, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    observed = observe(root)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "load_bearing_order_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    message = f"{len(observed.steps)} obligation(s), each scheduled after what it needs"
    return enforce(announce(COMMAND, decision, "load_bearing_order_held", message, {}))
