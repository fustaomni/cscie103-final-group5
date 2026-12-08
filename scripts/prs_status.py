# scripts/prs_status.py
"""prs:status -- every open pull request, its checks, merge state and queue entry (F.175).

SIX PULL REQUESTS GATING AT ONCE, ONE READER PER BRANCH. pr:logs reads one branch's failed run;
nothing read every open pull request's checks and merge state, or where each stood in the merge
queue, so a stuck pull request was found by hand. prs:status asks gh for the open pull requests
and GitHub's GraphQL mergeQueue for its entries, and reports both as prs-status/v1.

OBSERVE, THEN JUDGE (D.65). Each gh answer is parsed by its model at the boundary; an answer gh
could not give, or that does not parse, is recorded as unreadable, never as "no pull requests".
runs.prs_status refuses an unreadable answer, naming the gh command that gave it.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import Field, RootModel, ValidationError

from bounded import Exited, run
from command_outcome import announce
from contract_base import Contract, Reading
from repo_state import INTEGRATION_BRANCH
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "prs:status"
SUBJECT = "prs_status"
POLICY = ROOT / "policies" / "runs" / "prs_status"
ENTRYPOINT = "data.runs.prs_status.deny"
GH_DEADLINE = 60.0
LISTED = "number,headRefName,headRefOid,mergeStateStatus,statusCheckRollup"
# THE INTEGRATION BRANCH'S QUEUE, NAMED: Repository.mergeQueue with no branch reads the default
# branch's queue, and pr enqueues into develop's; the branch is passed, never left to a setting.
QUEUE = (
    "query($owner: String!, $name: String!, $branch: String!) {"
    " repository(owner: $owner, name: $name) {"
    " mergeQueue(branch: $branch) { entries(first: 100) {"
    " nodes { position state pullRequest { number } } } } } }"
)

Gh = Callable[[list[str]], tuple[int, str]]


class Check(Contract):
    """One status check on a pull request's head: a check run or a commit status."""

    name: str
    conclusion: str | None


class Queued(Contract):
    """A pull request's entry in the merge queue."""

    position: int
    state: str


class Pull(Contract):
    """One open pull request as prs-status/v1 reports it."""

    number: int
    head_branch: str
    head_sha: str
    merge_state: str
    queue: Queued | None
    checks: tuple[Check, ...]


class PrsRequest(Contract):
    """What prs:status observed before judging: whether each answer was readable, and the pulls."""

    listing_readable: bool
    queue_readable: bool
    pulls: tuple[Pull, ...]


class PrsStatus(Contract):
    """prs-status/v1: every open pull request, its checks, merge state and queue entry."""

    contract: Literal["prs-status/v1"] = "prs-status/v1"
    pulls: tuple[Pull, ...]


class _Rolled(Reading):
    """A statusCheckRollup entry: a CheckRun (name, status, conclusion) or StatusContext."""

    name: str = ""
    context: str = ""
    status: str | None = None
    conclusion: str | None = None
    state: str | None = None


class _Listed(Reading):
    number: int
    head_ref_name: str = Field(alias="headRefName")
    head_ref_oid: str = Field(alias="headRefOid")
    merge_state_status: str = Field(alias="mergeStateStatus")
    status_check_rollup: tuple[_Rolled, ...] = Field(default=(), alias="statusCheckRollup")


class _Listing(RootModel[tuple[_Listed, ...]]):
    pass


class _Number(Reading):
    number: int


class _Entry(Reading):
    position: int
    state: str
    pull_request: _Number | None = Field(default=None, alias="pullRequest")


class _Entries(Reading):
    nodes: tuple[_Entry, ...] = ()


class _Queue(Reading):
    entries: _Entries = _Entries()


class _Repository(Reading):
    merge_queue: _Queue | None = Field(default=None, alias="mergeQueue")


class _Data(Reading):
    repository: _Repository


class _Answer(Reading):
    data: _Data


def _gh(args: list[str]) -> tuple[int, str]:
    result = run(["gh", *args], deadline=GH_DEADLINE, cwd=ROOT)
    ended = result.termination
    return (ended.code if isinstance(ended, Exited) else -1), result.stdout


def _listing(gh: Gh) -> tuple[_Listed, ...] | None:
    code, out = gh(["pr", "list", "--state", "open", "--limit", "100", "--json", LISTED])
    try:
        return _Listing.model_validate_json(out).root if code == 0 else None
    except ValidationError:
        return None


def _queue(gh: Gh) -> dict[int, Queued] | None:
    asked = [
        "-F",
        "owner={owner}",
        "-F",
        "name={repo}",
        "-F",
        f"branch={INTEGRATION_BRANCH}",
        "-f",
        f"query={QUEUE}",
    ]
    code, out = gh(["api", "graphql", *asked])
    try:
        answer = _Answer.model_validate_json(out) if code == 0 else None
    except ValidationError:
        return None
    if answer is None:
        return None
    queue = answer.data.repository.merge_queue
    nodes = () if queue is None else queue.entries.nodes
    return {
        entry.pull_request.number: Queued(position=entry.position, state=entry.state)
        for entry in nodes
        if entry.pull_request is not None
    }


def _pull(listed: _Listed, queued: dict[int, Queued]) -> Pull:
    checks = tuple(
        Check(name=rolled.name or rolled.context, conclusion=rolled.conclusion or rolled.state)
        for rolled in listed.status_check_rollup
    )
    return Pull(
        number=listed.number,
        head_branch=listed.head_ref_name,
        head_sha=listed.head_ref_oid,
        merge_state=listed.merge_state_status,
        queue=queued.get(listed.number),
        checks=checks,
    )


def main(argv: Sequence[str] | None = None, *, gh: Gh = _gh) -> int:
    """prs:status -- read every open pull request and the merge queue, refusing what is unread."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        usage = "usage: mise run run prs:status"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, usage)
        return enforce(announce(COMMAND, stopped, "usage", usage, {}))
    listed = _listing(gh)
    queued = _queue(gh)
    request = PrsRequest(
        listing_readable=listed is not None,
        queue_readable=queued is not None,
        pulls=tuple(_pull(pull, queued or {}) for pull in listed or ()),
    )
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "github_unreadable")
        observed = request.model_dump(mode="json")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    status = PrsStatus(pulls=request.pulls)
    message = f"{len(status.pulls)} open pull request(s) read"
    return enforce(announce(COMMAND, decision, "prs_read", message, status.model_dump(mode="json")))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
