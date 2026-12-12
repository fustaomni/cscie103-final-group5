# scripts/parser_parity_rel.py
"""ING-009 is verified for release (B.84, ING-009 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts ING-009 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
parity record is judged again by runs.parser_parity, the policy the merge gate asks before merge
(B.22) and the run asks where it executes (B.61). Both must hold before the verdict, naming the
contract, the policy, the enforcement point and the proof, is recorded. A release whose record
is absent, unverified or unreadable, or whose parsers differ, is refused and nothing is
recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from parser_parity import SUBJECT, ParserParity, ParserParityCheck, judge, observe
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "parser-parity:release"
OBLIGATION = "ING-009 REL"
POLICY_PACKAGE = "runs.parser_parity"
POINT = "parser parity"
PROOF = "tests/test_ing_009_run.py::test_a_run_breaking_ing_009_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ParserParityCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "parity_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the parity record judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "parity_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=ParserParity.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds ING-009; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "parity_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
