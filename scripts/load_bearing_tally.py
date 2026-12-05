# scripts/load_bearing_tally.py
"""Enforce F.121: the load-bearing tally is counted from plan:status's own decision.

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation joins F.27's
obligation-to-step mapping with the state plan:status decides for every mapped step.
load-bearing-tally/v1 validates it at the boundary. runs.load_bearing_tally recounts the
obligations whose every step is decided done and refuses a tally that disagrees, an obligation
no step names, a mapped step plan:status did not decide, and an empty order. A mapping or a
status that cannot be read refuses: nothing unread is counted.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

import obligation_plan
from command_outcome import announce
from contract_base import Contract
from plan_status import decide as decide_status
from plan_status import gather, merged_prs_from_github
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "load_bearing_tally"
POLICY = ROOT / "policies" / "runs" / "load_bearing_tally"
ENTRYPOINT = "data.runs.load_bearing_tally.deny"
COMMAND = "load-bearing:tally"
REF = "origin/develop"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError, RuntimeError)

States = Callable[[Path], Mapping[str, str]]


class Tallied(Contract):
    """One obligation, the steps that deliver it, and the state plan:status decided for each."""

    n: int = Field(ge=1)
    contract: str = Field(min_length=1)
    stage: str = Field(min_length=1)
    steps: tuple[str, ...]
    states: tuple[str, ...]


class LoadBearingTally(Contract):
    """The mapping joined with plan:status's decision, judged by runs.load_bearing_tally."""

    CONTRACT_ID: ClassVar[str] = "load-bearing-tally/v1"
    contract: Literal["load-bearing-tally/v1"] = "load-bearing-tally/v1"
    obligations: tuple[Tallied, ...]
    done: int = Field(ge=0)


def _decided(root: Path) -> Mapping[str, str]:
    """The state plan:status itself decides for every step on the integration branch."""
    status = decide_status(gather(root, REF, merged_prs=merged_prs_from_github))
    return {step: found.state for step, found in status.steps.items()}


def _counted(obligation: Tallied) -> bool:
    decided = len(obligation.states) == len(obligation.steps)
    return bool(obligation.steps) and decided and all(s == "done" for s in obligation.states)


def _tallied(found: obligation_plan.Obligation, decided: Mapping[str, str]) -> Tallied:
    return Tallied(
        n=found.n,
        contract=found.contract,
        stage=found.stage,
        steps=found.steps,
        states=tuple(decided[step] for step in found.steps if step in decided),
    )


def observe(root: Path = ROOT, states: States = _decided) -> LoadBearingTally:
    """Join the mapping, validated at the boundary, with the decided state of each step."""
    mapping = obligation_plan.observe(root)
    decided = states(root)
    obligations = tuple(_tallied(found, decided) for found in mapping.obligations)
    done = sum(1 for obligation in obligations if _counted(obligation))
    return LoadBearingTally(obligations=obligations, done=done)


def judge(observed: LoadBearingTally) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, LoadBearingTally, reason)
    decision = decide(rejected)
    code = "load_bearing_tally_unobserved"
    return enforce(announce(COMMAND, decision, code, reasons(rejected), {}))


def main(*, root: Path = ROOT, states: States = _decided) -> int:
    """Count the load-bearing obligations from plan:status, refusing what cannot be read."""
    try:
        observed = observe(root, states)
    except UNOBSERVED as failure:
        reason = f"the obligation mapping or the plan status cannot be read: {failure}"
        return _unjudged(reason)
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "load_bearing_tally_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    total = len(observed.obligations)
    message = f"{observed.done} of {total} obligations are decided done by plan:status"
    tally = {"done": observed.done, "total": total}
    return enforce(announce(COMMAND, decision, "load_bearing_tally_kept", message, tally))


if __name__ == "__main__":
    raise SystemExit(main())
