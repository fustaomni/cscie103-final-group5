# scripts/check_run_read.py
"""check-run:read <pr> <check> -- a pull request's named check runs and why they ended (F.197).

A CHECK THAT FAILED WITH NOTHING TO READ. release:promote refused #480 because CodeQL concluded
unacceptably, yet code-scanning:alerts found no open alert on refs/pull/480/merge: the failure
lies in the check run itself. This reads the pull request's head commit, then that commit's check
runs of the given name, each parsed by its model at the boundary, and runs.check_run names every
run that failed, timed out or was cancelled by its own title and summary.

UNREAD IS NEVER PASSED. An answer gh could not give, or that does not parse, is refused, and so is
a check name with no run on the head commit.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from urllib.parse import quote

from pydantic import RootModel, ValidationError

from bounded import Exited, run
from command_outcome import announce
from contract_base import Contract, Reading
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "check-run:read"
SUBJECT = "check_run"
POLICY = ROOT / "policies" / "runs" / "check_run"
ENTRYPOINT = "data.runs.check_run.deny"
GH_DEADLINE = 60.0
USAGE = "usage: mise run run check-run:read <pull request number> <check name>   e.g. 480 CodeQL"

Gh = Callable[[list[str]], tuple[int, str]]


class Annotation(Contract):
    """One line a check run annotated, as the check wrote it (F.198)."""

    path: str
    line: int
    level: str
    title: str
    message: str


class CheckRun(Contract):
    """One check run on the pull request's head commit, and why it ended."""

    name: str
    status: str
    conclusion: str | None
    title: str
    summary: str
    url: str
    annotations: tuple[Annotation, ...] = ()


class CheckRunRequest(Contract):
    """What check-run:read observed: the pull request, the check, whether gh answered, the runs."""

    pull: int
    check: str
    head: str
    readable: bool
    runs: tuple[CheckRun, ...]


class _Head(Reading):
    sha: str


class _Pull(Reading):
    head: _Head


class _Output(Reading):
    title: str | None = None
    summary: str | None = None
    annotations_count: int = 0


class _Run(Reading):
    id: int = 0
    name: str
    status: str
    conclusion: str | None = None
    html_url: str = ""
    output: _Output = _Output()


class _Runs(Reading):
    check_runs: tuple[_Run, ...] = ()


class _Annotation(Reading):
    path: str = ""
    start_line: int = 0
    annotation_level: str = ""
    title: str | None = None
    message: str = ""


class _Annotations(RootModel[tuple[_Annotation, ...]]):
    """check-runs/<id>/annotations answers with a top-level array."""


def _gh(args: list[str]) -> tuple[int, str]:
    result = run(["gh", *args], deadline=GH_DEADLINE, cwd=ROOT)
    ended = result.termination
    return (ended.code if isinstance(ended, Exited) else -1), result.stdout


def _notes(one: _Run, gh: Gh) -> tuple[Annotation, ...] | None:
    """The lines a run annotated (F.198); none asked for when the run reports none."""
    if one.output.annotations_count == 0:
        return ()
    code, out = gh(["api", f"repos/{{owner}}/{{repo}}/check-runs/{one.id}/annotations"])
    try:
        read = _Annotations.model_validate_json(out).root if code == 0 else None
    except ValidationError:
        read = None
    if read is None:
        return None
    return tuple(
        Annotation(
            path=note.path,
            line=note.start_line,
            level=note.annotation_level,
            title=note.title or "",
            message=note.message,
        )
        for note in read
    )


def _run(one: _Run, notes: tuple[Annotation, ...]) -> CheckRun:
    return CheckRun(
        name=one.name,
        status=one.status,
        conclusion=one.conclusion,
        title=one.output.title or "",
        summary=one.output.summary or "",
        url=one.html_url,
        annotations=notes,
    )


def _head(pull: int, gh: Gh) -> str | None:
    code, out = gh(["api", f"repos/{{owner}}/{{repo}}/pulls/{pull}"])
    try:
        return _Pull.model_validate_json(out).head.sha if code == 0 else None
    except ValidationError:
        return None


def observe(pull: int, check: str, gh: Gh) -> CheckRunRequest:
    """The named check runs on the pull request's head commit, or an unreadable request."""
    head = _head(pull, gh)
    runs: tuple[CheckRun, ...] | None = None
    if head is not None:
        path = f"repos/{{owner}}/{{repo}}/commits/{head}/check-runs?check_name={quote(check)}"
        code, out = gh(["api", path])
        try:
            answer = _Runs.model_validate_json(out) if code == 0 else None
        except ValidationError:
            answer = None
        read = () if answer is None else answer.check_runs
        notes = [_notes(one, gh) for one in read]
        unread = answer is None or any(note is None for note in notes)
        pairs = zip(read, notes, strict=True)
        runs = None if unread else tuple(_run(one, note or ()) for one, note in pairs)
    return CheckRunRequest(
        pull=pull, check=check, head=head or "", readable=runs is not None, runs=runs or ()
    )


def main(argv: Sequence[str] | None = None, *, gh: Gh = _gh) -> int:
    """check-run:read <pr> <check> -- name each failed run of the check, refusing what is unread."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2 or not args[0].isdigit() or not args[1]:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    request = observe(int(args[0]), args[1], gh)
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = request.model_dump(mode="json")
    if decision.action != "proceed":
        code = refusal_code(decision, "check_failed")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = f"{request.check} passed on pull request {request.pull} at {request.head}"
    return enforce(announce(COMMAND, decision, "check_passed", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
