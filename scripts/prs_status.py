# scripts/prs_status.py
"""prs:status -- every open pull request, its checks, merge state and queue entry (F.175).

SIX PULL REQUESTS GATING AT ONCE, ONE READER PER BRANCH. pr:logs reads one branch's failed run;
nothing read every open pull request's checks and merge state, or where each stood in the merge
queue, so a stuck pull request was found by hand. prs:status asks gh for the open pull requests
and GitHub's GraphQL mergeQueue for its entries, and reports both as prs-status/v2.

OBSERVE, THEN JUDGE (D.65). Each gh answer is parsed by its model at the boundary; an answer gh
could not give, or that does not parse, is recorded as unreadable, never as "no pull requests".
runs.prs_status refuses an unreadable answer, naming the gh command that gave it.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, Field, RootModel, ValidationError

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
LISTED = (
    "number,headRefName,headRefOid,baseRefName,mergeStateStatus,statusCheckRollup,"
    "createdAt,updatedAt"
)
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
    base_branch: str
    merge_state: str
    mergeable_state: str
    created_at: AwareDatetime
    updated_at: AwareDatetime
    age_seconds: int
    queue: Queued | None
    checks: tuple[Check, ...]


class PrsRequest(Contract):
    """What prs:status observed before judging: whether each answer was readable, and the pulls."""

    listing_readable: bool
    queue_readable: bool
    mergeable_readable: bool
    pulls: tuple[Pull, ...]


class PrsStatus(Contract):
    """prs-status/v2: every open pull request, its checks, merge state, queue entry and age."""

    # v2 ADDS REQUIRED FIELDS (base branch, mergeable_state, age): a major bump, never v1 reshaped.
    contract: Literal["prs-status/v2"] = "prs-status/v2"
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
    base_ref_name: str = Field(alias="baseRefName")
    created_at: AwareDatetime = Field(alias="createdAt")
    updated_at: AwareDatetime = Field(alias="updatedAt")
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


class _Mergeable(Reading):
    """GET repos/{owner}/{repo}/pulls/<n>: only the REST mergeable_state is read (F.183)."""

    mergeable_state: str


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


def _queue(gh: Gh, branch: str) -> dict[int, Queued] | None:
    asked = [
        "-F",
        "owner={owner}",
        "-F",
        "name={repo}",
        "-F",
        f"branch={branch}",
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


def _mergeable(gh: Gh, number: int) -> str | None:
    """One pull request's REST mergeable_state, or None when gh gave none that parses."""
    code, out = gh(["api", f"repos/{{owner}}/{{repo}}/pulls/{number}"])
    try:
        return _Mergeable.model_validate_json(out).mergeable_state if code == 0 else None
    except ValidationError:
        return None


def _pull(listed: _Listed, queued: dict[int, Queued], mergeable: str, now: datetime) -> Pull:
    checks = tuple(
        Check(name=rolled.name or rolled.context, conclusion=rolled.conclusion or rolled.state)
        for rolled in listed.status_check_rollup
    )
    age = int((now - listed.created_at).total_seconds())
    return Pull(
        number=listed.number,
        head_branch=listed.head_ref_name,
        head_sha=listed.head_ref_oid,
        base_branch=listed.base_ref_name,
        merge_state=listed.merge_state_status,
        mergeable_state=mergeable,
        created_at=listed.created_at,
        updated_at=listed.updated_at,
        age_seconds=age,
        queue=queued.get(listed.number),
        checks=checks,
    )


def _now() -> datetime:
    return datetime.now(UTC)


def main(
    argv: Sequence[str] | None = None, *, gh: Gh = _gh, now: Callable[[], datetime] = _now
) -> int:
    """prs:status -- read every open pull request and the merge queue, refusing what is unread."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        usage = "usage: mise run run prs:status"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, usage)
        return enforce(announce(COMMAND, stopped, "usage", usage, {}))
    listed = _listing(gh)
    pulls = listed or ()
    # EACH BASE'S QUEUE (F.183): a pull request into main waits in main's queue, not develop's.
    bases = sorted({INTEGRATION_BRANCH, *(pull.base_ref_name for pull in pulls)})
    read = [_queue(gh, base) for base in bases]
    queued = {number: entry for one in read if one for number, entry in one.items()}
    mergeable = {pull.number: _mergeable(gh, pull.number) for pull in pulls}
    at = now()
    request = PrsRequest(
        listing_readable=listed is not None,
        queue_readable=all(one is not None for one in read),
        mergeable_readable=all(state is not None for state in mergeable.values()),
        pulls=tuple(_pull(pull, queued, mergeable[pull.number] or "", at) for pull in pulls),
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
