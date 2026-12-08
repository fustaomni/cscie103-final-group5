# scripts/check_course_files.py
"""check:course-files -- course manifests intact, staged course files on their pins (D.342).

PORTED FROM cs1090a-data-science's course-files gate, its three rules kept: JUDGE EVERYTHING,
THEN REPORT (every manifest and every failure in one pass); SILENCE IS NOT A PASS (a missing
file is named, never skipped); and it runs on every commit with no glob, because the case worth
catching is a commit touching something else while course files are already gone.

ADAPTED TO D.279. Upstream tracks its course files, so every checkout holds them. Here
course:vendor keeps them under the assignment's ignored data folder and commits only
course-manifest.toml, so the check is split by what a checkout can see:

  everywhere          a committed manifest is still there, and is exactly what course:vendor
                      writes, rendered back through D.279's own contract;
  where it is staged  every file the manifest pins is present with its pinned SHA-256; part of
                      an archive present is an archive with a file gone;
  where it is not     the manifest is named as not staged here: CI's designed state, said
                      aloud rather than passed in silence.

A pin changed inside a well-formed manifest still renders back to itself. It is caught wherever
the archive is staged, as a file that no longer matches; nowhere else holds the bytes to compare.

NO MANIFEST IS NOT A REFUSAL HERE, unlike upstream, whose old guard read one hard-coded path and
verified nothing. Manifests are found by course:vendor's own file name, so the two cannot drift
apart, and a project with nothing vendored must still commit: it is told nothing was checked,
never shown an OK.

ON THE SPINE: course-files/v1 is the evidence and runs.course_files decides.
"""

from __future__ import annotations

import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from command_outcome import announce
from contract_base import Contract
from course_vendor import MANIFEST, CourseManifest, rendered
from data_stage import digest
from gitenv import git
from spine import decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "check:course-files"
SUBJECT = "course_files"
POLICY = ROOT / "policies" / "runs" / "course_files"
ENTRYPOINT = "data.runs.course_files.deny"
USAGE = "usage: mise run run check:course-files"

Staged = Literal["absent", "complete", "partial"]


class ManifestJudgement(Contract):
    """One course manifest, judged: readable, generated, and its files where they are staged."""

    path: str
    readable: bool
    generated: bool
    staged: Staged
    missing: tuple[str, ...]
    differing: tuple[str, ...]


class CourseFilesObservation(Contract):
    """course-files/v1: every course manifest here, and every committed one now gone."""

    contract: Literal["course-files/v1"] = "course-files/v1"
    manifests: tuple[ManifestJudgement, ...]
    dropped: tuple[str, ...]


def _judge(root: Path, manifest: Path) -> ManifestJudgement:
    """One manifest read through D.279's contract, then its files wherever they are staged."""
    path = manifest.relative_to(root).as_posix()
    text = manifest.read_text(encoding="utf-8")
    try:
        pinned = CourseManifest.model_validate(tomllib.loads(text))
        # RENDERED FROM THE VALIDATED MODEL: what course:vendor would write for these entries.
        generated = rendered(pinned) == text
    except ValueError:
        return ManifestJudgement(
            path=path,
            readable=False,
            generated=False,
            staged="absent",
            missing=(),
            differing=(),
        )
    folder = manifest.parent
    prefix = folder.relative_to(root).as_posix()
    present = [entry for entry in pinned.file if (folder / entry.path).is_file()]
    staged: Staged
    if not present:
        staged = "absent"
    else:
        staged = "complete" if len(present) == len(pinned.file) else "partial"
    missing = tuple(
        f"{prefix}/{entry.path}"
        for entry in pinned.file
        if staged == "partial" and not (folder / entry.path).is_file()
    )
    differing = tuple(
        f"{prefix}/{entry.path}" for entry in present if digest(folder / entry.path) != entry.sha256
    )
    return ManifestJudgement(
        path=path,
        readable=True,
        generated=generated,
        staged=staged,
        missing=missing,
        differing=differing,
    )


def _dropped(root: Path, present: Sequence[Path]) -> tuple[str, ...]:
    """Every course manifest committed at HEAD that is gone from the working tree."""
    head = git("rev-parse", "--verify", "-q", "HEAD", cwd=root)
    if head.returncode == 1:
        # NO COMMIT YET: nothing committed can have been dropped.
        return ()
    listed = git("ls-tree", "-r", "--name-only", "HEAD", "--", "assignments", cwd=root)
    if head.returncode != 0 or listed.returncode != 0:
        problem = (head.stderr or listed.stderr).strip()
        raise OSError(f"HEAD's tree could not be read: {problem}")
    here = {path.relative_to(root).as_posix() for path in present}
    committed = (line for line in listed.stdout.splitlines() if line.endswith(f"/{MANIFEST}"))
    return tuple(sorted(path for path in committed if path not in here))


def observe(root: Path) -> CourseFilesObservation:
    """Every course manifest judged, and every committed one now gone, before any verdict."""
    found = sorted((root / "assignments").glob(f"*/{MANIFEST}"))
    return CourseFilesObservation(
        manifests=tuple(_judge(root, manifest) for manifest in found),
        dropped=_dropped(root, found),
    )


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT) -> int:
    """check:course-files: observed, judged by runs.course_files, reported in one pass."""
    if list(sys.argv[1:] if argv is None else argv):
        rejected = schema_verdict(SUBJECT, CourseFilesObservation, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    try:
        observed = observe(root)
    except (OSError, ValueError) as unreadable:
        reason = f"the evidence could not be read: {unreadable}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "evidence_unreadable", reason, {}))
    data = observed.model_dump(mode="json")
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "course_files_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    if not observed.manifests:
        message = "no course manifest: nothing pinned, nothing checked"
        return enforce(announce(COMMAND, decision, "no_course_manifests", message, data))
    judged = len(observed.manifests)
    staged = sum(1 for manifest in observed.manifests if manifest.staged == "complete")
    absent = [manifest.path for manifest in observed.manifests if manifest.staged == "absent"]
    message = f"{judged} course manifest(s) judged, {staged} staged and on their pins"
    if absent:
        message += f"; not staged here: {', '.join(absent)}"
    return enforce(announce(COMMAND, decision, "course_files_intact", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
