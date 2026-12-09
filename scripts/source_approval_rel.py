# scripts/source_approval_rel.py
"""Each source's profile and approval is verified for release (C.30 first, then C.33 to C.38).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts a source's
approval only with its release verdict: the tag's release:verify record is read and validated,
then the source is judged by runs.source_approval, the policy the source approval gate asks
before merge (F.103) and source-approval:run asks after a run (C.20). Both must hold before the
verdict, naming the contract, the policy, the enforcement point and the proof, is recorded. A
release whose record is absent, unverified or unreadable, whose source is undeclared, or whose
source is not approved, is refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from source_approval import SUBJECT, SourceApproval, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "source-approval:release"
POLICY_PACKAGE = "runs.source_approval"
POINT = "source approval"
# EACH SOURCE'S OBLIGATION, AS THE PLAN NAMES IT: C.30 and C.33 to C.38.
OBLIGATIONS = {
    "train": "SRC-001",
    "client": "SRC-002",
    "electricity_prices": "SRC-003",
    "gas_prices": "SRC-004",
    "forecast_weather": "SRC-005",
    "historical_weather": "SRC-006",
    "weather_station_to_county_mapping": "SRC-007",
}
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def proof(contract: str) -> str:
    """The runtime proof that the contract's pair bites, as its RUN step names it."""
    slug = contract.lower().replace("-", "_")
    return f"tests/test_{slug}_run.py::test_a_run_breaking_{slug}_is_refused"


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SourceApproval, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "source_unverified", reasons(rejected), {}))


def main(tag: str, source: str, *, root: Path = ROOT) -> int:
    """release <tag> <source>: the verified record read, the source judged, its verdict kept."""
    try:
        contract = OBLIGATIONS[source]
        released = verified(root, tag)
        observed = observe((source,), root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {source} in {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "source_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=f"{contract} REL",
        contract_id=SourceApproval.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=proof(contract),
    )
    path = record(root, verdict)
    message = f"{tag} holds {contract} for {source}; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "source_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:3])))
