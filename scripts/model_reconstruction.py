# scripts/model_reconstruction.py
"""Enforce OPS-007's pair: a rebuilt model is judged numerically equivalent, never identical (F.38).

The same commit and the same seed must give a test MAE within 0.5% of the original and every
prediction within 1e-6; only then is the rebuild NUMERICALLY EQUIVALENT, and otherwise it is NOT
EQUIVALENT. A declaration that loosens either tolerance or drops either pin is refused.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "model_reconstruction"
POLICY = ROOT / "policies" / "runs" / "model_reconstruction"
ENTRYPOINT = "data.runs.model_reconstruction.deny"
RECONSTRUCTION = "contracts/model-reconstruction.toml"
COMMAND = "model-reconstruction:gate"


class ModelReconstruction(Contract):
    """The committed rule a rebuilt model is judged by."""

    CONTRACT_ID: ClassVar[str] = "model-reconstruction/v1"
    contract: Literal["model-reconstruction/v1"]
    same_commit: bool = Field(strict=True)
    same_seed: bool = Field(strict=True)
    mae_relative_tolerance: float = Field(gt=0)
    prediction_tolerance: float = Field(gt=0)
    equivalent_label: str = Field(min_length=1)
    failing_label: str = Field(min_length=1)


class ModelReconstructionCheck(Contract):
    """The rule, as the policy reads it."""

    same_commit: bool
    same_seed: bool
    mae_relative_tolerance: float
    prediction_tolerance: float
    equivalent_label: str
    failing_label: str


def observe(root: Path = ROOT) -> ModelReconstructionCheck:
    """Read the rule, validated at the boundary."""
    declared = from_document(
        ModelReconstruction, tomllib.loads((root / RECONSTRUCTION).read_text(encoding="utf-8"))
    )
    return ModelReconstructionCheck(
        same_commit=declared.same_commit,
        same_seed=declared.same_seed,
        mae_relative_tolerance=declared.mae_relative_tolerance,
        prediction_tolerance=declared.prediction_tolerance,
        equivalent_label=declared.equivalent_label,
        failing_label=declared.failing_label,
    )


def judge(observed: ModelReconstructionCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ModelReconstructionCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "reconstruction_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the reconstruction rule, refusing one that cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{RECONSTRUCTION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "reconstruction_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "a rebuilt model is judged on the same commit and seed within both tolerances"
    return enforce(announce(COMMAND, decision, "reconstruction_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
