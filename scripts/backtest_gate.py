# scripts/backtest_gate.py
"""Enforce F.294: the forecast backtest the score task runs is bounded and labelled.

The declaration fixes how past forecasts are made for the forecast-error chart: origins are
taken backward from the Champion's test end, inside its out-of-sample test window and at most 20
of them; the Champion alone scores them, from features read as of each origin's cutoff block;
every forecast is labelled apart from live ones and written once per key, insert-only, so a live
forecast is never overwritten. A change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "backtest"
POLICY = ROOT / "policies" / "runs" / "backtest"
ENTRYPOINT = "data.runs.backtest.deny"
DECLARATION = "contracts/backtest.toml"
COMMAND = "backtest:gate"


class Backtest(Contract):
    """The committed declaration of how past forecasts are made and kept apart."""

    CONTRACT_ID: ClassVar[str] = "backtest/v1"
    contract: Literal["backtest/v1"]
    window: str = Field(min_length=1)
    origins: int = Field(ge=1)
    order: str = Field(min_length=1)
    model: str = Field(min_length=1)
    features: str = Field(min_length=1)
    batch_prefix: str = Field(min_length=1)
    write: str = Field(min_length=1)
    live_forecasts: str = Field(min_length=1)


def observe(root: Path = ROOT) -> Backtest:
    """Read the declaration, validated at the boundary."""
    return from_document(
        Backtest,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: Backtest) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, Backtest, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "backtest_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed backtest declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "backtest_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the backtest stays inside the Champion's test window, labelled, once per key"
    return enforce(announce(COMMAND, decision, "backtest_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
