# scripts/model_reproducibility.py
"""Enforce ML-004: registered MLflow reproducibility (E.14).

The declaration fixes what a registered run must make reproducible (timeline, pages 13-14): it
logs its Git commit, its Delta feature version with the source clone and its fingerprint, its
splits, its parameters, its runtime, its run id and its model version; its signature and its test
artifacts are validated before merge; one run is recreated from its source clone and fingerprint
and labelled EXACT or LINEAGE_ONLY. A change that loosens any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "model_reproducibility"
POLICY = ROOT / "policies" / "runs" / "model_reproducibility"
ENTRYPOINT = "data.runs.model_reproducibility.deny"
DECLARATION = "contracts/model-reproducibility.toml"
COMMAND = "model-reproducibility:gate"


class ModelReproducibility(Contract):
    """The committed declaration of what a registered MLflow run must make reproducible."""

    CONTRACT_ID: ClassVar[str] = "model-reproducibility/v1"
    contract: Literal["model-reproducibility/v1"]
    logged: tuple[str, ...] = Field(min_length=1)
    signature: str = Field(min_length=1)
    test_artifacts: str = Field(min_length=1)
    recreation: str = Field(min_length=1)
    labels: tuple[str, ...] = Field(min_length=1)


def observe(root: Path = ROOT) -> ModelReproducibility:
    """Read the declaration, validated at the boundary."""
    return from_document(
        ModelReproducibility,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: ModelReproducibility) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ModelReproducibility, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "reproducibility_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed reproducibility declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "reproducibility_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "every registered run logs what reproduces it and is recreated to a label"
    return enforce(announce(COMMAND, decision, "reproducibility_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
