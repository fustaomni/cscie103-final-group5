# scripts/snapshot_manifest_run.py
"""Prove INT-004's pair where the run executes (F.51).

Before a run's readers pin their tables, the snapshot manifest declaration is observed and
judged by the same policy that gates the merge. A run whose manifest breaks INT-004 is refused,
and a run whose declaration cannot be observed fails closed.
"""

from pathlib import Path

from command_outcome import announce
from snapshot_manifest import ROOT, SUBJECT, SnapshotManifest, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

COMMAND = "snapshot-manifest:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SnapshotManifest, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "manifest_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge the manifest a run of target reads, refusing what breaks or cannot be read."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the snapshot manifest for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "manifest_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the {target} run reads every source at one manifest snapshot"
    return enforce(announce(COMMAND, decision, "manifest_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
