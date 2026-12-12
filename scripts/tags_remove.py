# scripts/tags_remove.py
"""tags:remove -- stray tags removed from origin, read back, then here (D.347).

Ported from cs1090a-data-science's tags:remove (PI.118). A STRAY TAG IS REMOVED; A RECORD NEVER.
A release is what release writes: an annotated tag whose message records the job run it
exports, so a name shaped like a release without that record is a stray. An archive/ tag records
a retirement branches:retire made. A tag only on origin is refused, because its message cannot
be read here. Origin goes first, by full ref so no branch can match, and is READ BACK and judged
again before anything here is touched. Without --yes nothing changes: the removal is planned.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code
from tags_list import observe

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "tags_remove"
POLICY = ROOT / "policies" / "runs" / "tags_remove"
ENTRYPOINT = "data.runs.tags_remove.deny"
RELEASE_FIELD = "Job run:"
ARCHIVE = "archive/"
YES = "--yes"
FORMAT = "--format=%(objecttype)\n%(contents)"


class NamedTag(Contract):
    name: str
    here: bool
    on_origin: bool
    records_job_run: bool
    archive_prefixed: bool


class TagRemovalEvidence(Contract):
    """tag-removal/v1: each named tag as it stands, and origin as read back after a push."""

    contract: Literal["tag-removal/v1"] = "tag-removal/v1"
    origin_listed: bool
    error: str | None = None
    options: tuple[str, ...] = ()
    tags: tuple[NamedTag, ...]
    read_back: bool | None = None
    kept: tuple[str, ...] = ()


class RemovalResult(Contract):
    outcome: Literal["planned", "removed", "refused"]
    message: str
    evidence: TagRemovalEvidence
    decision: Decision


def _records_job_run(root: Path, name: str) -> bool:
    """Whether the tag here is annotated and its message records a job run, as release writes."""
    shown = git("for-each-ref", FORMAT, f"refs/tags/{name}", cwd=root)
    kind, _, contents = shown.stdout.partition("\n")
    lines = contents.splitlines()
    return kind == "tag" and any(line.startswith(RELEASE_FIELD) for line in lines)


def observe_removal(
    root: Path, names: Sequence[str], options: Sequence[str] = ()
) -> TagRemovalEvidence:
    """Each named tag as it stands now, here and on origin, before anything changes."""
    listed, listing = observe(root)
    tags = tuple(
        NamedTag(
            name=name,
            here=name in listing.local,
            on_origin=name in listing.origin,
            records_job_run=_records_job_run(root, name),
            archive_prefixed=name.startswith(ARCHIVE),
        )
        for name in names
    )
    return TagRemovalEvidence(
        origin_listed=listed.origin_listed, error=listed.error, options=tuple(options), tags=tags
    )


def _refused(evidence: TagRemovalEvidence) -> RemovalResult | None:
    found = evaluate(evidence, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action == "proceed":
        return None
    return RemovalResult(
        outcome="refused", message=reasons(found), evidence=evidence, decision=decision
    )


def remove_tags(
    root: Path, names: Sequence[str], *, yes: bool, options: Sequence[str] = ()
) -> RemovalResult:
    """Judged; then planned, or removed from origin, read back, judged, and removed here."""
    evidence = observe_removal(root, names, options)
    refusal = _refused(evidence)
    if refusal is not None:
        return refusal
    named = ", ".join(names)
    decision = decide(evaluate(evidence, SUBJECT, POLICY, ENTRYPOINT))
    if not yes:
        message = f"would remove {named} from origin, read origin back, then remove it here"
        return RemovalResult(
            outcome="planned", message=message, evidence=evidence, decision=decision
        )
    for tag in evidence.tags:
        if tag.on_origin:
            git("push", "origin", f":refs/tags/{tag.name}", cwd=root)
    listed, after = observe(root)
    kept = tuple(name for name in names if name in after.origin)
    checked = evidence.model_copy(update={"read_back": listed.origin_listed, "kept": kept})
    refusal = _refused(checked)
    if refusal is not None:
        return refusal
    for tag in evidence.tags:
        if tag.here:
            git("tag", "--delete", tag.name, cwd=root)
    message = f"removed {named} from origin, read origin back, then removed it here"
    return RemovalResult(outcome="removed", message=message, evidence=checked, decision=decision)


def main(argv: Sequence[str] | None = None) -> int:
    """tags:remove <tag>... [--yes]: a planned removal, or a removal read back and enforced."""
    args = list(sys.argv[1:] if argv is None else argv)
    options = tuple(arg for arg in args if arg.startswith("-") and arg != YES)
    names = [arg for arg in args if not arg.startswith("-")]
    result = remove_tags(ROOT, names, yes=YES in args, options=options)
    if result.outcome == "refused":
        code = refusal_code(result.decision, "tags_remove_refused")
    else:
        code = "tags_removed" if result.outcome == "removed" else "tags_remove_planned"
    data = result.model_dump(mode="json")
    return enforce(announce("tags:remove", result.decision, code, result.message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
