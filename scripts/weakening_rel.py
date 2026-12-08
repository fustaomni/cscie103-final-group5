# scripts/weakening_rel.py
"""GOV-002 is verified for release (F.75, GOV-002 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts GOV-002 only with
its release verdict: the tag's release:verify record is read and validated, then the range the
tag carries since it left main is judged by runs.test_weakening, read from that base so a
release never loosens its own judge (F.48). Both must hold before the verdict, naming the
contract, the policy, the enforcement point and the proof, is recorded. A release whose record
is absent, unverified or unreadable, or whose range weakens a test undeclared, is refused and
nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from gitenv import git
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict
from weakening import RELEASE_BASES, ROOT, SUBJECT, RangeWeakening, judge, observe_range

COMMAND = "test-weakening:release"
OBLIGATION = "GOV-002 REL"
POLICY_PACKAGE = "runs.test_weakening"
POINT = "test-weakening:gate"
PROOF = "tests/test_gov_002_run.py::test_a_run_breaking_gov_002_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def observe(root: Path, tag: str) -> RangeWeakening:
    """The range the tag carries since it left main, beside the exceptions it declares."""
    base = RELEASE_BASES["prod"]
    found = git("merge-base", "--end-of-options", base, tag, cwd=root)
    if found.returncode != 0:
        raise ValueError(f"cannot find where {tag} left {base}")
    return observe_range(str(found.stdout).strip(), tag, root=root)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RangeWeakening, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "weakening_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT, policy: Path | None = None) -> int:
    """release <tag>: the verified record read, the range judged by its base, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root, tag)
        decision, why = judge(observed, root=root, policy=policy)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    if decision.action != "proceed":
        code = refusal_code(decision, "weakening_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=RangeWeakening.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds GOV-002; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "weakening_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
