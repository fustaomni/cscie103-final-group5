# scripts/definition_of_done_rel.py
"""GOV-003 is verified for release (F.76, GOV-003 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts GOV-003 only with
its release verdict: the tag's release:verify record is read and validated, then the plan the
release ships is judged by runs.definition_of_done, the policy that gates the merge (F.116) and
the run (F.49). Both must hold before the verdict, naming the contract, the policy, the
enforcement point and the proof, is recorded. A release whose record is absent, unverified or
unreadable, or whose plan breaks GOV-003, is refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from definition_of_done import ROOT, SUBJECT, DefinitionOfDone, judge, observe
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

COMMAND = "definition-of-done:release"
OBLIGATION = "GOV-003 REL"
POLICY_PACKAGE = "runs.definition_of_done"
POINT = "definition of done"
PROOF = (
    "tests/test_definition_of_done_gate.py::test_a_change_breaking_gov_003_is_refused_by_the_gate"
)
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, DefinitionOfDone, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "done_release_unobserved", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, GOV-003 judged on the release, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "done_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=DefinitionOfDone.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds GOV-003; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "done_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
