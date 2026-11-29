# scripts/source_approval_gate.py
"""The source approval gate (F.103): C.16's pair, asked before an ingestion change merges.

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the paths this branch
changes against origin/develop. An ingestion path names the sources it touches, and one that
names none touches all seven, so an unknown path is never read as harmless. source-approval/v1
validates the approvals file and runs.source_approval decides. The exit code is the enforcement:
1 when the policy refuses, 2 when nothing can be judged, and either one fails the quality gate.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

import source_approval
from bounded import Exited, run
from source_approval import SOURCES

ROOT = Path(__file__).resolve().parent.parent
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


def main(*, root: Path = ROOT, paths: Sequence[str] | None = None) -> int:
    """Exit 0 to proceed, 1 when runs.source_approval refuses, 2 when it cannot judge."""
    listed = changed(root) if paths is None else tuple(paths)
    if listed is None:
        print(f"source approval: cannot list the paths changed against {BASE}", file=sys.stderr)
        return 2
    try:
        observed = source_approval.observe(touched(listed), root)
    except (OSError, ValueError) as failure:
        where = source_approval.APPROVALS
        print(f"source approval: {where} cannot be judged: {failure}", file=sys.stderr)
        return 2
    decision, said = source_approval.judge(observed)
    if decision.action != "proceed":
        print(f"source approval refused: {said}", file=sys.stderr)
        return 1
    print(f"source approval: {len(observed.touched)} touched source(s), all approved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
