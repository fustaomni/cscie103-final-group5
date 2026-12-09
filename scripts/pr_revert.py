# scripts/pr_revert.py
"""pr:revert -- undo a merged pull request with one commit that cancels its merge (D.353).

PORTED FROM cs1090a-recsys's pr:revert (RS.23), the sanctioned way to undo shared work where the
rule against rewriting lineage offered nothing in its place. A revert adds a commit; the merge
stays in history and nothing is force-pushed. --mainline 1 keeps the branch that was merged into:
reverting against the other parent would undo develop and keep the change. It is applied with
--no-commit so its one commit is written once, never made and then amended.

Refused, as upstream refuses: a pull request never merged, one squashed or rebased so no merge
commit exists to invert, and one against any branch but develop. The commit says that merging the
branch again brings nothing until this revert is itself reverted, as git records an undone merge.

ADAPTED, FIRST-CLASS. Upstream switched the caller's checkout to a new branch; here the revert
lands in the current feature worktree, refused when that is develop, main or dirty. Every commit
here carries Plan-Step, so the revert names the steps the reverted commits named, read from their
own trailers, and a merge naming none is refused. Each refusal has a code on the spine.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field, JsonValue, NonNegativeInt, ValidationError

from bounded import Exited, run
from command_outcome import CommandOutcome, announce
from contract_base import Contract, Reading
from gitenv import git
from repo_state import INTEGRATION_BRANCH, PROTECTED_BRANCHES
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "pr:revert"
SUBJECT = "pr_revert"
POLICY = ROOT / "policies" / "runs" / "pr_revert"
ENTRYPOINT = "data.runs.pr_revert.deny"
FIELDS = "number,title,state,baseRefName,mergeCommit"
USAGE = "usage: pr:revert <number>  (the merged pull request to undo)"
# THE FIRST PARENT IS THE BRANCH THAT WAS MERGED INTO.
KEEP_PARENT = 1
GH_DEADLINE = 60.0

Reader = Callable[[int], tuple[bool, str]]


class _MergeCommit(Reading):
    oid: str


class PullRequest(Reading):
    """A pull request as gh reports it, validated where it enters."""

    number: NonNegativeInt
    title: str
    state: str
    base: str = Field(alias="baseRefName")
    merge_commit: _MergeCommit | None = Field(alias="mergeCommit")


class RevertObservation(Contract):
    """pr-revert/v1: the pull request, the steps its commits named, and this checkout."""

    CONTRACT_ID: ClassVar[str] = "pr-revert/v1"

    contract: Literal["pr-revert/v1"] = "pr-revert/v1"
    number: NonNegativeInt
    read: bool
    detail: str
    state: str
    base: str
    merge_commit: str
    title: str
    steps: tuple[str, ...]
    branch: str
    protected: bool
    dirty: bool


def read_from_github(number: int) -> tuple[bool, str]:
    """The pull request's fields as gh returns them, or its error text."""
    # THE BOUNDED RUNNER, AS pr_checks READS GITHUB (D.169): a deadline and a typed ending.
    argv = ["gh", "pr", "view", str(number), "--json", FIELDS]
    result = run(argv, deadline=GH_DEADLINE, cwd=ROOT)
    ended = result.termination
    return isinstance(ended, Exited) and ended.code == 0, result.stdout


def _git(root: Path, *args: str) -> tuple[int, str, str]:
    done = git(*args, cwd=root)
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def steps_of(root: Path, merge: str) -> tuple[str, ...]:
    """Every Plan-Step the merged commits named: what the revert undoes."""
    code, out, _ = _git(
        root,
        "log",
        "--format=%(trailers:key=Plan-Step,valueonly)",
        "--end-of-options",
        f"{merge}^1..{merge}^2",
    )
    if code != 0:
        return ()
    found = {part.strip() for line in out.splitlines() for part in line.split(",")}
    return tuple(sorted(step for step in found if step))


def observe(number: int, root: Path, read_pr: Reader) -> RevertObservation:
    """The pull request as GitHub reports it, the steps it carried, and where we stand."""
    _, branch, _ = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    branch = "" if branch == "HEAD" else branch
    _, status, _ = _git(root, "status", "--porcelain=v1", "--untracked-files=no")
    ok, text = read_pr(number)
    found: PullRequest | None = None
    detail = ""
    if not ok:
        detail = text.strip() or "gh could not read it"
    else:
        try:
            found = PullRequest.model_validate_json(text)
        except ValidationError as error:
            detail = f"not a pull request ({error.error_count()} problem(s))"
    merge = found.merge_commit.oid if found and found.merge_commit else ""
    steps: tuple[str, ...] = ()
    if merge:
        _git(root, "fetch", "--quiet", "origin", INTEGRATION_BRANCH)
        steps = steps_of(root, merge)
    return RevertObservation(
        number=number,
        read=found is not None,
        detail=detail,
        state=found.state if found else "",
        base=found.base if found else "",
        merge_commit=merge,
        title=found.title if found else "",
        steps=steps,
        branch=branch,
        protected=branch == "" or branch in PROTECTED_BRANCHES,
        dirty=bool(status),
    )


def _outcome(verdict: str, code: str, message: str, data: dict[str, JsonValue]) -> int:
    """An outcome decided outside the spine: a usage refusal, or an effect that failed."""
    outcome = CommandOutcome.model_validate(
        {"command": COMMAND, "outcome": verdict, "code": code, "message": message, "data": data}
    )
    print(json.dumps(outcome.model_dump(), indent=2))
    return outcome.exit_code


def main(
    argv: Sequence[str] | None = None, root: Path = ROOT, read_pr: Reader = read_from_github
) -> int:
    """Revert one merged pull request into this feature branch, judged before anything moves."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1 or not args[0].isdigit() or int(args[0]) == 0:
        return _outcome("refused", "usage", f"{USAGE}  (got {args})", {})
    number = int(args[0])
    observed = observe(number, root, read_pr)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "pr_revert_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    merge = observed.merge_commit
    data: dict[str, JsonValue] = {
        "number": number,
        "merge_commit": merge,
        "steps": list(observed.steps),
        "branch": observed.branch,
    }
    applied, out, error = _git(root, "revert", "--mainline", str(KEEP_PARENT), "--no-commit", merge)
    if applied != 0:
        message = (
            f"the revert did not apply cleanly: {error or out}; resolve it here and commit, "
            "or abandon it with mise run run merge:abort"
        )
        return _outcome("failed", "revert_conflicted", message, data)
    title = f'revert: "{observed.title}" (#{number})'
    body = (
        f"This reverts the merge of pull request #{number} ({merge[:12]}), keeping parent "
        f"{KEEP_PARENT}: the branch it was merged into.\n\nThe merge stays in history; this "
        "adds the commit that cancels it. Merging that branch again will bring nothing until "
        "this revert is itself reverted, which is how git records an undone merge."
    )
    trailers = "\n".join(f"Plan-Step: {step}" for step in observed.steps)
    recorded, _, error = _git(root, "commit", "--quiet", "-m", title, "-m", body, "-m", trailers)
    if recorded != 0:
        return _outcome("failed", "revert_not_recorded", f"git refused the commit: {error}", data)
    _, head, _ = _git(root, "rev-parse", "HEAD")
    message = (
        f"{observed.branch}: {head[:12]} reverts #{number} ({merge[:12]}); next: mise run run pr"
    )
    return enforce(announce(COMMAND, decision, "reverted", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
