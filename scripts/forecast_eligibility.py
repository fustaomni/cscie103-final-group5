# scripts/forecast_eligibility.py
"""Enforce ML-001: when, for what and from which blocks a forecast may be made (E.11).

The declaration names the forecast time (11:00 Europe/Tallinn on day D), how often it is issued
(once per data_block_id), its horizon (every target hour of local day D+1, so 23, 24 or 25
hours), its grain, and its feature cutoff: only blocks at or before the forecast's block,
verified per source file, nothing from day D+1, and a late feature fails the as-of replay.
A change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "forecast_eligibility"
POLICY = ROOT / "policies" / "runs" / "forecast_eligibility"
ENTRYPOINT = "data.runs.forecast_eligibility.deny"
DECLARATION = "contracts/forecast-eligibility.toml"
COMMAND = "forecast-eligibility:gate"


class ForecastEligibility(Contract):
    """The committed declaration of when and from what a forecast may be made."""

    CONTRACT_ID: ClassVar[str] = "forecast-eligibility/v1"
    contract: Literal["forecast-eligibility/v1"]
    forecast_time: str = Field(min_length=1)
    issued: str = Field(min_length=1)
    horizon: str = Field(min_length=1)
    horizon_hours: list[int] = Field(min_length=1)
    grain: list[str] = Field(min_length=1)
    feature_cutoff: str = Field(min_length=1)
    block_per_source: str = Field(min_length=1)
    day_d_plus_1: str = Field(min_length=1)
    late_feature: str = Field(min_length=1)


def observe(root: Path = ROOT) -> ForecastEligibility:
    """Read the declaration, validated at the boundary."""
    return from_document(
        ForecastEligibility,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: ForecastEligibility) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ForecastEligibility, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "eligibility_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed forecast-eligibility declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "eligibility_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "11:00 Tallinn on day D, every hour of D+1, only blocks at or before the forecast"
    return enforce(announce(COMMAND, decision, "eligibility_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
