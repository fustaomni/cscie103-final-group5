# scripts/release_verdict.py
"""A contract's release verdict, recorded with its evidence (the REL obligations, F.76 first).

release-verdict/v1 names the four parts every verdict carries: the contract, the policy that
decided it, the enforcement point that asks that policy before merge, and the proof that the pair
bites. A verdict is written only for a tag whose release:verify record (verification/v1, D.379)
says verified, and only after the contract's own policy has decided the released tree; one
verdict per obligation per tag, at .artifacts/release-verdicts/<tag>/<obligation>.json.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from contract_base import Contract
from release_verify import RECORDS, VerifyRecord

VERDICTS = Path(".artifacts") / "release-verdicts"


class ReleaseVerdict(Contract):
    """release-verdict/v1: one obligation's verdict for one released tag, naming its parts."""

    CONTRACT_ID: ClassVar[str] = "release-verdict/v1"
    contract: Literal["release-verdict/v1"] = "release-verdict/v1"
    tag: str = Field(min_length=1)
    commit: str = Field(min_length=1)
    obligation: str = Field(min_length=1)
    contract_id: str = Field(min_length=1)
    policy: str = Field(min_length=1)
    enforcement_point: str = Field(min_length=1)
    proof: str = Field(min_length=1)


def verified(root: Path, tag: str) -> VerifyRecord:
    """The tag's release:verify record, validated; a record that is not verified is refused."""
    text = (root / RECORDS / f"{tag}.json").read_text(encoding="utf-8")
    record = VerifyRecord.model_validate_json(text)
    if not record.verified:
        raise ValueError(f"{tag} has no verified release record")
    return record


def record(root: Path, verdict: ReleaseVerdict) -> Path:
    """Write the verdict at .artifacts/release-verdicts/<tag>/<obligation>.json."""
    name = verdict.obligation.replace(" ", "-")
    target = root / VERDICTS / verdict.tag / f"{name}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(verdict.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return target
