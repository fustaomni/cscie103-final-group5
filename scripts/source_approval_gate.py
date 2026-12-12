# scripts/source_approval_gate.py
"""The source approval gate (F.103): C.16's pair, asked before an ingestion change merges.

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the paths this branch
changes against origin/develop. An ingestion path names the sources it touches, and one that
names none touches all seven, so an unknown path is never read as harmless. source-approval/v1
validates the approvals file and runs.source_approval decides; an approvals file that cannot be
validated, or a diff git cannot list, is refused on the spine too, never passed unjudged.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import source_approval
from bounded import Exited, run
from command_outcome import announce
from source_approval import SOURCES, SourceApproval
from spine import decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "source-approval:gate"
BASE = "origin/develop"
INGESTION = ("src/prosumers_pipeline/bronze/",)


def changed(root: Path, base: str = BASE) -> tuple[str, ...] | None:
    """The paths this branch changes against its base; None when git cannot say."""
    command = ["git", "diff", "--name-only", f"{base}...HEAD"]
    listed = run(command, deadline=60.0, cwd=root, env=None)
    ended = listed.termination
    if not (isinstance(ended, Exited) and ended.code == 0):
        return None
    return tuple(line for line in listed.stdout.splitlines() if line)


def _names(path: str) -> set[str]:
    parts = Path(path)
    return {*parts.parts, parts.stem}


def touched(paths: Sequence[str]) -> tuple[str, ...]:
    """The sources an ingestion change touches: those it names, else all seven."""
    ingestion = [path for path in paths if path.startswith(INGESTION)]
    named = tuple(source for source in SOURCES if any(source in _names(p) for p in ingestion))
    if ingestion and not named:
        return SOURCES
    return named


def observe(paths: Sequence[str], root: Path) -> SourceApproval:
    """The committed approvals beside the sources these paths touch, validated at the boundary."""
    return source_approval.observe(touched(paths), root)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(source_approval.SUBJECT, SourceApproval, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "approvals_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT, paths: Sequence[str] | None = None) -> int:
    """source-approval:gate: observed, judged by runs.source_approval, reported in one pass."""
    listed = changed(root) if paths is None else tuple(paths)
    if listed is None:
        return _unjudged(f"cannot list the paths changed against {BASE}")
    try:
        observed = observe(listed, root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{source_approval.APPROVALS} cannot be validated: {failure}")
    found = evaluate(
        observed, source_approval.SUBJECT, source_approval.POLICY, source_approval.ENTRYPOINT
    )
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "source_approval_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    message = f"{len(observed.touched)} touched source(s), all approved"
    return enforce(announce(COMMAND, decision, "sources_approved", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
