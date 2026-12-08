# scripts/dr_reconstruction.py
"""Enforce OPS-006's pair: a disaster recovery reconstruction is named by its checks (F.37).

A reconstruction is EXACT only when its source manifest, training fingerprint, layer
fingerprints and gold rule all match production, and FUNCTIONAL otherwise. Any other name, a
claim its checks contradict, or a rebuild into the production namespace is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "dr_reconstruction"
POLICY = ROOT / "policies" / "runs" / "dr_reconstruction"
ENTRYPOINT = "data.runs.dr_reconstruction.deny"
RECONSTRUCTION = "contracts/dr-reconstruction.toml"
COMMAND = "dr-reconstruction:gate"


class Checks(Contract):
    """The four comparisons against production, each passed or failed."""

    source_manifest: bool = Field(strict=True)
    training_fingerprint: bool = Field(strict=True)
    layer_fingerprints: bool = Field(strict=True)
    gold_rule: bool = Field(strict=True)


class DrReconstruction(Contract):
    """The committed record of the latest reconstruction and the name it claims."""

    CONTRACT_ID: ClassVar[str] = "dr-reconstruction/v1"
    contract: Literal["dr-reconstruction/v1"]
    production: str = Field(min_length=1)
    rebuilt_into: str = Field(min_length=1)
    claimed: str = Field(min_length=1)
    checks: Checks


class DrReconstructionCheck(Contract):
    """The reconstruction record, as the policy reads it."""

    production: str
    rebuilt_into: str
    claimed: str
    checks: Checks


def observe(root: Path = ROOT) -> DrReconstructionCheck:
    """Read the record, validated at the boundary."""
    declared = from_document(
        DrReconstruction, tomllib.loads((root / RECONSTRUCTION).read_text(encoding="utf-8"))
    )
    return DrReconstructionCheck(
        production=declared.production,
        rebuilt_into=declared.rebuilt_into,
        claimed=declared.claimed,
        checks=declared.checks,
    )


def judge(observed: DrReconstructionCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, DrReconstructionCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "reconstruction_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the reconstruction record, refusing one that cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{RECONSTRUCTION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "reconstruction_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the reconstruction is named by its checks and rebuilt outside production"
    return enforce(announce(COMMAND, decision, "reconstruction_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
