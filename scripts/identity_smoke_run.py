# scripts/identity_smoke_run.py
"""Prove INT-007's pair where the run executes (F.46).

Before a run deploys or reads, the identity smoke declaration is observed and judged by the
same policy that gates the merge. A run whose identities break INT-007 is refused, and a run
whose declaration cannot be observed fails closed.
"""

from pathlib import Path

from command_outcome import announce
from identity_smoke import ROOT, SUBJECT, IdentityProof, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

COMMAND = "identity-smoke:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, IdentityProof, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "identities_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge the identities a run of target uses, refusing what breaks or cannot be read."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the identity smoke for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "identities_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the {target} run uses only identities INT-007 proves"
    return enforce(announce(COMMAND, decision, "identities_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
