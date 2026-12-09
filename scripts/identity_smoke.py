# scripts/identity_smoke.py
"""Every identity that deploys or reads is proven before the pipeline runs (D.16, INT-007).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is
contracts/identity-smoke.toml beside contracts/security-matrix.toml. identity-proof/v1
validates both; runs.identity_smoke refuses an identity with no probe and a probe that
expects access the authorization matrix does not grant.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from authorization_matrix import MATRIX, Role, SecurityMatrix
from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "identity_smoke"
POLICY = ROOT / "policies" / "runs" / "identity_smoke"
ENTRYPOINT = "data.runs.identity_smoke.deny"
SMOKE = "contracts/identity-smoke.toml"
COMMAND = "identity-smoke:gate"


class Probe(Contract):
    """One access an identity is expected to have, proven by querying it."""

    object: str
    action: str


class Identity(Contract):
    """One identity: the principal it acts as and the probes that prove its access."""

    identity: str
    principal: str
    probes: tuple[Probe, ...]


class IdentitySmoke(Contract):
    """identity-smoke/v1: contracts/identity-smoke.toml."""

    CONTRACT_ID: ClassVar[str] = "identity-smoke/v1"
    contract: Literal["identity-smoke/v1"] = "identity-smoke/v1"
    identities: tuple[Identity, ...]


class IdentityProof(Contract):
    """identity-proof/v1: the declared identities beside the authorization matrix's roles."""

    CONTRACT_ID: ClassVar[str] = "identity-proof/v1"
    contract: Literal["identity-proof/v1"] = "identity-proof/v1"
    roles: tuple[Role, ...]
    identities: tuple[Identity, ...]


def observe(root: Path = ROOT) -> IdentityProof:
    """The committed identities and matrix, validated at the boundary."""
    smoke = from_document(IdentitySmoke, tomllib.loads((root / SMOKE).read_text(encoding="utf-8")))
    matrix = from_document(
        SecurityMatrix, tomllib.loads((root / MATRIX).read_text(encoding="utf-8"))
    )
    return IdentityProof(roles=matrix.roles, identities=smoke.identities)


def judge(observed: IdentityProof) -> tuple[Decision, str]:
    """runs.identity_smoke's decision over the declared identities."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, IdentityProof, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "identities_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """The identity smoke gate (D.65): observed, judged by runs.identity_smoke, in one pass."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{SMOKE} or {MATRIX} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "identity_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{len(observed.identities)} identity(ies), each probed within the matrix"
    return enforce(announce(COMMAND, decision, "identities_proven", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
