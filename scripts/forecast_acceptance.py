# scripts/forecast_acceptance.py
"""Enforce ML-007: the immutable first-accepted forecast (E.17).

The declaration fixes how the daily batch-scoring task accepts a forecast (E.6, timeline
page 13): the first forecast accepted for a target hour on the full grain is kept; a later
forecast for that key never updates it, because the MERGE only inserts when not matched;
every accepted row is stamped with accepted_at; and the later forecast is logged to
ops_rejected_forecasts. A change that loosens any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "forecast_acceptance"
POLICY = ROOT / "policies" / "runs" / "forecast_acceptance"
ENTRYPOINT = "data.runs.forecast_acceptance.deny"
DECLARATION = "contracts/forecast-acceptance.toml"
COMMAND = "forecast-acceptance:gate"


class ForecastAcceptance(Contract):
    """The committed declaration of how scoring accepts a forecast, once."""

    CONTRACT_ID: ClassVar[str] = "forecast-acceptance/v1"
    contract: Literal["forecast-acceptance/v1"]
    key: tuple[str, ...] = Field(min_length=1)
    matched_action: str = Field(min_length=1)
    stamp: str = Field(min_length=1)
    rejected_log: str = Field(min_length=1)


def observe(root: Path = ROOT) -> ForecastAcceptance:
    """Read the declaration, validated at the boundary."""
    return from_document(
        ForecastAcceptance,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: ForecastAcceptance) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ForecastAcceptance, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "acceptance_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed forecast acceptance, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "acceptance_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the first accepted forecast for each target hour is kept"
    return enforce(announce(COMMAND, decision, "acceptance_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
