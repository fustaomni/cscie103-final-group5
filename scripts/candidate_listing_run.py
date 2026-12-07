# scripts/candidate_listing_run.py
"""The candidate listing is frozen once per run, where the run executes (B.60, ING-006 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed candidate
listing declaration the run reads. candidate-listing/v1 validates it at the boundary, and
runs.candidate_listing, the policy the merge gate (B.19) asks, decides it again before the run
lists its candidates. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from candidate_listing import SUBJECT, CandidateListing, judge, observe
from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "candidate-listing:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, CandidateListing, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "listing_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.60): runs.candidate_listing judges the listing the run takes."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the candidate listing for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "listing_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the candidate listing on {target} is frozen once, at the start of the run"
    return enforce(announce(COMMAND, decision, "listing_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
