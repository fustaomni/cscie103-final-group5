# scripts/contracts_gate_rel.py
"""GOV-001 is verified for release (F.74, GOV-001 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts GOV-001 only with
its release verdict: the tag's release:verify record is read and validated, then the governed
layers the release ships are judged by runs.contracts_gate, the policy contracts:gate asks before
merge (C.1) and the run (F.47). Both must hold before the verdict, naming the contract, the
policy, the enforcement point and the proof, is recorded. A release whose record is absent,
unverified or unreadable, or whose tree holds code ahead of its agreed schema, is refused and
nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from contracts_gate import ENTRYPOINT, POLICY, ROOT, SUBJECT, ContractsGate, observe
from release_verdict import ReleaseVerdict, record, verified
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

COMMAND = "contracts:release"
OBLIGATION = "GOV-001 REL"
POLICY_PACKAGE = "runs.contracts_gate"
POINT = "contracts:gate"
PROOF = "tests/test_gov_001_run.py::test_a_run_breaking_gov_001_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def judge(observed: ContractsGate) -> tuple[Decision, str]:
    """runs.contracts_gate's decision over the governed layers a release ships."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ContractsGate, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "contracts_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, GOV-001 judged on the release, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "contracts_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=ContractsGate.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds GOV-001; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "contracts_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
