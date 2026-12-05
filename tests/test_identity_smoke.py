# tests/test_identity_smoke.py
"""Every identity that deploys or reads is proven before the pipeline runs (D.16, INT-007).

REAL OPA JUDGES EVERY PROOF: identity-proof/v1 validates the observation and
runs.identity_smoke decides, so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

import identity_smoke
from authorization_matrix import Permit, Role
from identity_smoke import Identity, IdentityProof, Probe

READER = "${var.reader_principal}"
ROW = Role(
    role="team-reader",
    principal=READER,
    permits=(Permit(object="schema:${var.schema}", actions=("USE_SCHEMA", "SELECT")),),
)
SELECT = Probe(object="schema:${var.schema}", action="SELECT")


def _judged(*probes: Probe) -> tuple[str, str]:
    identity = Identity(identity="team-reader", principal=READER, probes=probes)
    decision, said = identity_smoke.judge(IdentityProof(roles=(ROW,), identities=(identity,)))
    return decision.action, said


def test_a_probed_identity_inside_the_matrix_proceeds() -> None:
    """D.16: the passing case, so each refusal below is the rule biting."""
    action, said = _judged(SELECT)
    assert action == "proceed", said


def test_an_identity_without_a_probe_is_refused() -> None:
    """D.16: an identity that declares no probe is never assumed to work."""
    action, said = _judged()
    assert action != "proceed"
    assert "declares no probe" in said


def test_a_probe_expecting_ungranted_access_is_refused() -> None:
    """D.16: a probe may expect only what the authorization matrix grants."""
    action, said = _judged(Probe(object="schema:${var.schema}", action="MODIFY"))
    assert action != "proceed"
    assert "MODIFY" in said


def test_the_committed_identities_proceed() -> None:
    """D.16: the committed identities are probed and inside the committed matrix."""
    observed = identity_smoke.observe()
    assert observed.identities, "no identity is declared, so nothing was judged"
    decision, said = identity_smoke.judge(observed)
    assert decision.action == "proceed", said
