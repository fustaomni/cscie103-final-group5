# scripts/stream_offsets_run.py
"""Prove SLV-006's pair where the run executes (B.65).

Before a run reads its streams, the stream-offsets declaration is observed and judged by the
same policy that gates the merge. A run whose declaration breaks SLV-006 is refused, and a run
whose declaration cannot be observed fails closed.
"""

from pathlib import Path

from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict
from stream_offsets import ROOT, SUBJECT, StreamOffsets, judge, observe

COMMAND = "stream-offsets:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, StreamOffsets, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "offsets_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge the stream offsets a run of target reads, refusing what breaks or cannot be read."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the stream offsets for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "offsets_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the {target} run reads its streams as SLV-006 declares"
    return enforce(announce(COMMAND, decision, "offsets_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
