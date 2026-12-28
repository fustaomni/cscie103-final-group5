"""Open a pull request, verify its checks, and merge it synchronously.

WHY THIS BLOCKS, HAVING ORIGINALLY NOT
The first version enabled auto-merge and returned immediately, reporting state
BLOCKED. The reasoning was that a laptop-side loop reimplements state GitHub
already owns. That was wrong about who pays: the cost moved to the person, who
watched the Actions tab and confirmed the merge by hand on twelve consecutive
pull requests.

WHY AUTO-MERGE IS NOT USED AT ALL
GitHub changed it on 25 March 2026, undocumented: auto-merge can no longer be
ENABLED until every requirement is already met, returning HTTP 422. That leaves
it useful only where it is unnecessary. The release hit exactly this --
"Required status check 'quality gate' is queued" -- and the pull request then sat
green and unmerged. The async completion path is separately reported as never
firing under rulesets.

The merge endpoint is called directly instead: synchronous, and it returns a
real result rather than a promise.

AN INTENT IS NOT AN OUTCOME
That endpoint verifies nothing -- it "doesn't care about failing PR checks" --
and a 200 can carry merged: false. So this observes, verifies, acts, and then
observes the RESULT:

    OBSERVE   poll until every check reports a conclusion
    VERIFY    every conclusion acceptable, none still running, and not zero
    ACT       merge synchronously
    OBSERVE   parse the response and confirm merged is true

ONE POLL LOOP, WHERE THERE WERE TWO PHASES AND THREE BUGS

This ran `gh pr checks --watch` and then a separate settle loop. Two mechanisms
for one job, and the watch was the fragile one. Each fix revealed the next:

  1. The watch ran with check=False and its exit code DISCARDED. When it
     returned early nothing noticed, and the settle phase -- budgeted at 120s
     for rollup LAG -- silently inherited the wait for the whole gate. Invisible
     until CI grew from 1m07s to 9m37s after Nix was added to the runner.

  2. Bounding it with capture_output=True bought the exit code at the cost of
     live feedback: nine minutes of silence, then fifty identical status
     refreshes dumped at once.

  3. Then the watch's LONG-LIVED CONNECTION dropped -- `Post
     https://api.github.com/graphql: connection reset by peer` -- seconds into a
     nine-minute gate, and the PR sat green and unmerged while the task reported
     failure. The same shape as bug 1, through a different door.

Hardening it further meant a retry loop plus substring-matching gh's stderr to
tell a dropped connection from a failing check, because gh returns exit 1 for
both. The settle loop already polled and had no connection to lose.

So the watch is gone. Polling tolerates a blip by definition -- a failed poll is
one that told us nothing -- and the documented fix for exactly this shape is to
"capture the status and treat a failure as not-yet-visible so the loop keeps
polling".

THE OPPOSITE BUG IS ALSO GUARDED. Monitors that "wrapped every poll in catch
{ transient }" meant "a standing failure silenced the watcher forever". A
consecutive-failure threshold surfaces a real outage while absorbing blips.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import time
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from command_outcome import CommandOutcome
from contract_base import Contract, Reading, from_document
from gitenv import git
from nix_remediation import ActionableError
from opa import denials, query
from publish_push import publish

ROOT = Path(__file__).resolve().parent.parent
PROTECTED = {"develop", "main"}

# HOW LONG THE WAIT MAY TAKE, AND WHY THE NUMBER IS WHAT IT IS.
#
# Sized from measurement, not preference: the quality gate ran 1m07s before Nix
# was installed on the runner and 9m37s after, because a cold runner downloads
# the installer, then realises a devShell it has never built -- including
# open-policy-agent from source, which has no Linux substitute.
#
# Twenty minutes leaves room for a cold cache and a slow runner while staying
# far below the six-hour GitHub job limit, so a genuinely hung workflow still
# fails here rather than being waited on indefinitely.
#
# ONE BUDGET, NOT TWO. The old split had a watch budget and a settle budget, and
# the settle one -- meant for seconds of rollup lag -- ended up absorbing the
# whole gate when the watch returned early.
CHECKS_COMPLETE_TIMEOUT = 1200

# Registration is fast: a workflow appears within seconds of a push.
CHECKS_APPEAR_TIMEOUT = 120

POLL_INTERVAL = 5

# A HEARTBEAT ONLY AFTER A LONG UNCHANGED STRETCH. The loop reports what
# changed; this is what keeps a quiet wait from looking like a hang. Sixty
# seconds sits eight polls above the slowest one, so it never fires on
# consecutive passes.
#
# MEASURED, NOT ASSUMED. The pull request that introduced this waited 5m16s on
# the quality gate and printed six lines -- one when the wait began, then one a
# minute -- where printing every poll would have produced about fifty. This
# comment first claimed the gate concludes in about a minute; that figure came
# from a push to main, and a pull request's gate takes several.
HEARTBEAT = 60

# HOW MANY CONSECUTIVE POLL FAILURES BEFORE THE WAIT GIVES UP.
#
# A single blip must not end a nine-minute wait -- that was the bug this loop
# replaces. Tolerating failures forever is the opposite bug, documented just as
# clearly: monitors that swallowed every transient error meant a standing
# failure "silenced the watcher forever". Three in a row is standing.
POLL_FAILURE_THRESHOLD = 3


class GhFailed(SystemExit):
    """A gh call that exited non-zero, carrying what gh printed so a read can be judged (D.383)."""

    def __init__(self, message: str, stderr: str) -> None:
        super().__init__(message)
        self.stderr = stderr


def gh(*args: str, check: bool = True) -> str:
    """THE ONE SEAM TO GITHUB: every call, read or write, passes here, so a proof replaces it."""
    result = subprocess.run(["gh", *args], capture_output=True, text=True, check=False, cwd=ROOT)
    if check and result.returncode != 0:
        print(result.stderr.strip(), file=sys.stderr)
        reason = result.stderr.strip() or f"exit {result.returncode}"
        raise GhFailed(f"gh {' '.join(args)} failed", reason)
    return result.stdout


# A READ IS ASKED AGAIN, A WRITE NEVER (D.383). GitHub answers some reads with a 5xx, a 408 or a
# 429 the next request does not meet; a 404 or an authorization refusal is a mistake to surface.
TRANSIENT = (
    "http 5",
    "http 408",
    "http 429",
    "timed out",
    "timeout",
    "connection reset",
    "connection refused",
    "eof",
)


def gh_read(*args: str) -> str:
    """A read-only gh call, asked again on a transient failure up to the poll threshold (D.383).

    D.104 gave pr's polls a threshold and named reasons; its one-shot reads had neither, so a
    single 503 ended a publication whose gate had passed. A write never comes through here.
    """
    failures: list[str] = []
    for attempt in range(1, POLL_FAILURE_THRESHOLD + 1):
        # THROUGH gh(), NEVER BESIDE IT: a proof that replaces gh keeps this read off GitHub.
        try:
            return gh(*args)
        except GhFailed as failed:
            failures.append(failed.stderr)
            if not any(marker in failed.stderr.lower() for marker in TRANSIENT):
                break
        if attempt < POLL_FAILURE_THRESHOLD:
            shown = f"read failed ({attempt}/{POLL_FAILURE_THRESHOLD}): {failures[-1]}"
            print(shown, file=sys.stderr)
            time.sleep(poll_delay())
    raise SystemExit(f"gh {' '.join(args)} failed {len(failures)} time(s): " + "; ".join(failures))


class CheckConclusion(StrEnum):
    """Every conclusion GitHub reports.

    DEFINED BEFORE Check, WHICH ANNOTATES A FIELD WITH IT. `from __future__
    import annotations` makes that annotation lazy, so a forward reference PARSES
    and passes both lint and mypy -- then fails when pydantic resolves it at class
    creation. Ordering is load-bearing here and no static gate catches it.

    An unrecognised value fails validation, which is the intent: REST API version
    2026-03-10 removed merge_commit_sha from pull request responses, and
    automation reading it "does not crash -- it reads null and keeps going",
    surfacing days later as a deploy to the wrong commit.
    """

    SUCCESS = "SUCCESS"
    NEUTRAL = "NEUTRAL"
    SKIPPED = "SKIPPED"
    FAILURE = "FAILURE"
    CANCELLED = "CANCELLED"
    TIMED_OUT = "TIMED_OUT"
    ACTION_REQUIRED = "ACTION_REQUIRED"
    STARTUP_FAILURE = "STARTUP_FAILURE"
    STALE = "STALE"


PASSING_CONCLUSIONS = frozenset(
    {CheckConclusion.SUCCESS, CheckConclusion.NEUTRAL, CheckConclusion.SKIPPED}
)

# A COMMIT STATUS SETTLES BY ITS STATE (D.517): success passes, failure and error fail, pending
# and expected keep the wait open. Any other state fails validation, as an unknown conclusion does.
STATUS_CONCLUSIONS: dict[str, CheckConclusion | None] = {
    "SUCCESS": CheckConclusion.SUCCESS,
    "FAILURE": CheckConclusion.FAILURE,
    "ERROR": CheckConclusion.FAILURE,
    "PENDING": None,
    "EXPECTED": None,
}


class MergeState(StrEnum):
    """GitHub's mergeStateStatus: exactly these eight values (D.19).

    A conflict is spelled DIRTY; CONFLICTING is not one of them, and a guard that
    checked it sailed past a conflicting PR. An unrecognised value fails here.
    """

    BEHIND = "BEHIND"
    BLOCKED = "BLOCKED"
    CLEAN = "CLEAN"
    DIRTY = "DIRTY"
    DRAFT = "DRAFT"
    HAS_HOOKS = "HAS_HOOKS"
    UNKNOWN = "UNKNOWN"
    UNSTABLE = "UNSTABLE"


class Check(Reading):
    """One status check on the pull request.

    extra="ignore" rather than "forbid": gh returns a dozen fields in
    statusCheckRollup -- startedAt, detailsUrl, workflowName -- and forbidding
    them would fail on data we deliberately do not read. MergeResult forbids,
    because its three fields ARE the contract.
    """

    name: str = ""
    conclusion: CheckConclusion | None = None

    @field_validator("conclusion", mode="before")
    @classmethod
    def empty_means_pending(cls, value: object) -> object:
        """gh reports a pending check as "", not null.

        The enum found this on its first real call. Normalised so pending has
        ONE representation, while an unrecognised non-empty value still fails.
        """
        return None if value == "" else value

    @model_validator(mode="before")
    @classmethod
    def a_status_reads_as_a_check(cls, value: object) -> object:
        """A commit status is named by its context and settled by its state (D.517).

        statusCheckRollup is a union: a StatusContext carries context and state, never name and
        conclusion, so read as a check run it was nameless and never settled.
        """
        if not isinstance(value, dict) or "context" not in value:
            return value
        state = str(value.get("state", ""))
        if state not in STATUS_CONCLUSIONS:
            raise ValueError(f"unknown commit status state: {state!r}")
        conclusion = STATUS_CONCLUSIONS[state]
        return {"name": value["context"], "conclusion": conclusion.value if conclusion else None}


class PullRequest(Reading):
    """The PR as gh reports it, VALIDATED AT THE BOUNDARY.

    `gh --json` is GitHub's API response relayed through a CLI -- an external
    service output, which is what the boundary rule names: data crossing a trust
    boundary gets a model, validated once and trusted after.
    """

    model_config = ConfigDict(populate_by_name=True)

    number: int
    state: str
    merge_state: MergeState = Field(alias="mergeStateStatus")
    url: str
    checks: tuple[Check, ...] = Field(default=(), alias="statusCheckRollup")
    base: str = Field(default="", alias="baseRefName")

    @property
    def is_merged(self) -> bool:
        return self.state == "MERGED"

    @property
    def is_terminal(self) -> bool:
        return self.state in {"MERGED", "CLOSED"}

    @property
    def checks_settled(self) -> bool:
        """Every registered check has reported a conclusion."""
        return bool(self.checks) and all(c.conclusion is not None for c in self.checks)


class MergeResult(Contract):
    """What the merge endpoint actually returned.

    strict and extra="forbid" deliberately. These three fields are GitHub's
    documented PullRequestMergeResult and all are required; a field appearing or
    vanishing means the contract moved.
    """

    merged: bool
    sha: str
    message: str


class QueueTarget(Reading):
    """What the merge queue needs of a pull request (D.331).

    id is the node id enqueuePullRequest takes; head, its headRefOid, is passed as
    expectedHeadOid so a head that moved after the gate is refused rather than queued; queued is
    GitHub's isMergeQueueEnabled, whether the base requires the queue at all.
    """

    model_config = ConfigDict(populate_by_name=True)

    id: str
    head: str = Field(alias="headRefOid")
    queued: bool = Field(alias="isMergeQueueEnabled")
    # ALREADY IN THE QUEUE (D.449): a resumed pr:merge waits on the entry, never enqueues twice.
    in_queue: bool = Field(default=False, alias="isInMergeQueue")


class MergeCommit(Reading):
    """The commit a pull request landed as, and its parents' ids (D.331)."""

    oid: str
    parents: tuple[str, ...]


class _QueueRepository(Reading):
    model_config = ConfigDict(populate_by_name=True)

    pull_request: QueueTarget = Field(alias="pullRequest")


class _QueueData(Reading):
    repository: _QueueRepository


class _QueueAnswer(Reading):
    data: _QueueData


class _Entry(Reading):
    position: int | None = None


class _Enqueued(Reading):
    model_config = ConfigDict(populate_by_name=True)

    entry: _Entry | None = Field(default=None, alias="mergeQueueEntry")


class _EnqueueData(Reading):
    model_config = ConfigDict(populate_by_name=True)

    enqueued: _Enqueued | None = Field(default=None, alias="enqueuePullRequest")


class _EnqueueAnswer(Reading):
    data: _EnqueueData | None = None


class _Oid(Reading):
    oid: str


class _Parents(Reading):
    nodes: tuple[_Oid, ...] = ()


class _Landed(Reading):
    oid: str
    parents: _Parents


class _Removal(Reading):
    reason: str | None = None


class _Removals(Reading):
    nodes: tuple[_Removal, ...] = ()


class _Merged(Reading):
    model_config = ConfigDict(populate_by_name=True)

    state: str
    in_queue: bool = Field(alias="isInMergeQueue")
    merge_commit: _Landed | None = Field(default=None, alias="mergeCommit")
    # THE LATEST REMOVAL GITHUB RECORDED, read in the same poll (D.335).
    removals: _Removals = Field(default_factory=_Removals, alias="timelineItems")


class _MergedRepository(Reading):
    model_config = ConfigDict(populate_by_name=True)

    pull_request: _Merged = Field(alias="pullRequest")


class _MergedData(Reading):
    repository: _MergedRepository


class _MergedAnswer(Reading):
    data: _MergedData


# THE REPOSITORY, FILLED IN BY gh FROM THE CURRENT CHECKOUT, as check:ruleset's queries do.
REPOSITORY = ("-F", "owner={owner}", "-F", "name={repo}")
QUEUE_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, "
    "name: $name) { pullRequest(number: $number) { id headRefOid isMergeQueueEnabled "
    "isInMergeQueue } } }"
)
ENQUEUE_MUTATION = (
    "mutation($id: ID!, $head: GitObjectID!) { enqueuePullRequest(input: "
    "{pullRequestId: $id, expectedHeadOid: $head}) { mergeQueueEntry { position } } }"
)
MERGED_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, "
    "name: $name) { pullRequest(number: $number) { state isInMergeQueue "
    "mergeCommit { oid parents(first: 2) { nodes { oid } } } "
    "timelineItems(last: 1, itemTypes: [REMOVED_FROM_MERGE_QUEUE_EVENT]) "
    "{ nodes { ... on RemovedFromMergeQueueEvent { reason } } } } } }"
)

PR_FIELDS = "number,state,mergeStateStatus,statusCheckRollup,url,baseRefName"


def _view_args(number: int | None) -> list[str]:
    """gh pr view's arguments: this branch's pull request, or the one named by number (D.352)."""
    named = [] if number is None else [str(number)]
    return ["pr", "view", *named, "--json", PR_FIELDS]


def _named(number: int | None) -> tuple[int, ...]:
    """A number to pass on only when one was given (D.352).

    pr's own calls carry no number, so each of its functions is called exactly as before and
    every proof that replaces one of them still sees the call shape it was written for.
    """
    return () if number is None else (number,)


def pr_state(number: int | None = None) -> PullRequest:
    """The PR, or a hard failure.

    For one-shot callers that cannot proceed without an answer. The poll loop
    uses observe_pull_request instead, which reports "not yet known" rather than
    raising.
    """
    # model_validate_json, not model_validate(json.loads(...)): pydantic-core
    # decodes and validates in a single Rust pass.
    return PullRequest.model_validate_json(gh(*_view_args(number)))


class PollFailure(Contract):
    """A poll that told us nothing, and why (D.104): the reason is kept, never discarded."""

    reason: str


def observe_pull_request(number: int | None = None) -> PullRequest | PollFailure:
    """The PR as gh reports it, or a PollFailure naming why it could not be observed.

    A FAILURE MEANS "NOT YET KNOWN", NOT "NOTHING TO REPORT", AND IT SAYS WHY (D.104).
    gh() raises on a non-zero exit, which is right for a one-shot call and wrong
    inside a poll loop: a dropped connection would end a nine-minute wait on a
    network blip. The documented fix for exactly this shape is to "capture the
    status and treat a failure as not-yet-visible so the loop keeps polling".

    The caller counts consecutive failures, so a blip is absorbed and a standing
    failure still surfaces.
    """
    result = subprocess.run(
        ["gh", *_view_args(number)],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
    )
    if result.returncode != 0:
        detail = (result.stderr.strip().splitlines() or ["no output"])[-1]
        return PollFailure(reason=f"gh pr view exited {result.returncode}: {detail}")

    try:
        return PullRequest.model_validate_json(result.stdout)
    except ValidationError as error:
        # A SHAPE CHANGE IS NOT TRANSIENT, but it is also not this loop's to
        # diagnose. A PollFailure lets the threshold surface it as a persistent
        # failure rather than crashing mid-wait with a validation traceback.
        first = str(error).splitlines()[0]
        return PollFailure(reason=f"the reply did not match PullRequest: {first}")


def poll_delay() -> float:
    """The interval, jittered.

    WHY JITTER AT ALL: fixed intervals from several machines "re-poll in
    lockstep and re-trip the shared secondary rate limit". A small random spread
    costs nothing and removes that synchronisation.

    WHY secrets AND NOT random: ruff flags random.uniform under S311, "standard
    pseudo-random generators are not suitable for cryptographic purposes". That
    is true and irrelevant here -- nothing about a poll interval is a secret.
    But the only argument for random was speed, on a call made once per
    five-second sleep, so taking the suppression would have been paying a
    reader's attention forever to save nothing.

    secrets.randbelow gives the same spread with no question to answer. A
    # noqa here would be a small permanent tax on whoever reads it next.
    """
    spread_ms = secrets.randbelow(int(POLL_INTERVAL * 500))
    return POLL_INTERVAL + spread_ms / 1000


class Readiness(Contract):
    """merge.readiness's verdict on one observation of the PR."""

    decision: Literal["wait", "merge", "refuse"]
    reasons: tuple[str, ...] = ()


class _ExpectedChecks(Contract):
    """contracts/expected-checks.toml: the checks a merge must see (D.77), each with its app."""

    checks: tuple[str, ...] = Field(min_length=1)
    owners: dict[str, str]

    @model_validator(mode="after")
    def _every_check_owned(self) -> _ExpectedChecks:
        """An app for exactly every expected check (D.218): none unowned, none left over."""
        if set(self.owners) != set(self.checks):
            raise ValueError("owners must name the app of exactly every expected check")
        return self


EXPECTED_CHECKS_FILE = ROOT / "contracts" / "expected-checks.toml"


def expected_checks() -> tuple[str, ...]:
    """Every check a merge must see, DECLARED, not inferred from what happened to register.

    GitGuardian registered 9s and 22s after the quality gate on #82 and #87; a check that
    never registered at all would have read as nothing to object to.
    """
    text = EXPECTED_CHECKS_FILE.read_text(encoding="utf-8")
    return from_document(_ExpectedChecks, tomllib.loads(text)).checks


def check_owners() -> dict[str, str]:
    """Each expected check's GitHub App slug: the only suite pr:checks may re-request (D.218)."""
    text = EXPECTED_CHECKS_FILE.read_text(encoding="utf-8")
    return dict(from_document(_ExpectedChecks, tomllib.loads(text)).owners)


def missing_checks(observed: PullRequest) -> tuple[str, ...]:
    """The expected checks this observation does not show at all."""
    present = {check.name for check in observed.checks}
    return tuple(name for name in expected_checks() if name not in present)


def judged(observed: PullRequest) -> str:
    """The checks a decision judged: the record of that decision, not a first snapshot."""
    seen = ", ".join(
        f"{check.name}={check.conclusion.value if check.conclusion else 'PENDING'}"
        for check in observed.checks
    )
    return f"checks judged: {seen}"


def readiness(observed: PullRequest, expected: tuple[str, ...] | None = None) -> Readiness:
    """Ask merge.readiness whether this PR may merge now, from GitHub's own verdict.

    Every VISIBLE check being green is not enough: a finished check already on the
    head commit can answer while the PR's required run has not registered, and
    GitHub reports BLOCKED until it concludes. Nor is every REGISTERED check: the
    policy also judges the declared expected checks, so one that never appears waits.
    """
    names = expected_checks() if expected is None else expected
    payload: dict[str, object] = {
        "pull_request": observed.model_dump(mode="json"),
        "expected_checks": list(names),
    }
    return from_document(
        Readiness,
        {
            "decision": query("data.merge.readiness.decision", payload),
            "reasons": denials("data.merge.readiness.deny", payload),
        },
    )


def wait_for_checks_to_register(deadline: float, number: int | None = None) -> bool:
    """Checks do not exist the instant a PR is created.

    Separate from the main wait because "no checks yet" and "checks not finished"
    are different states, and only the first has a short, predictable bound.
    """
    while time.monotonic() < deadline:
        observed = observe_pull_request(*_named(number))
        if isinstance(observed, PollFailure):
            print(f"poll failed while checks register: {observed.reason}", file=sys.stderr)
        elif observed.checks:
            # A FIRST SNAPSHOT, LABELLED AS ONE: later checks still register (D.77).
            print("first checks registered: " + ", ".join(c.name for c in observed.checks))
            return True
        time.sleep(poll_delay())
    return False


@dataclass(frozen=True)
class Progress:
    """What the wait last said, and when."""

    said: str | None = None
    # WHEN THIS PENDING SET WAS FIRST REPORTED, for the heartbeat's elapsed time.
    since: float = 0.0
    # WHEN ANYTHING WAS LAST PRINTED, so a heartbeat waits a full interval.
    said_at: float = 0.0


def report(progress: Progress, pending: str, now: float) -> tuple[Progress, str | None]:
    """The line this poll should print, if any, and the state to carry forward.

    AN UNCHANGED STATE IS NOT NEWS. The loop printed its pending list on every
    pass, so a one-minute gate produced a dozen identical lines in a terminal
    and in every recorded run. A change is reported; an unchanged wait says
    nothing until it has been quiet for HEARTBEAT seconds, and then says how
    long it has waited.
    """
    if pending != progress.said:
        return Progress(said=pending, since=now, said_at=now), f"waiting: {pending}"
    if now - progress.said_at >= HEARTBEAT:
        elapsed = int(now - progress.since)
        line = f"still waiting: {pending} ({elapsed // 60}m{elapsed % 60:02d}s)"
        return replace(progress, said_at=now), line
    return progress, None


class ChecksPendingError(ActionableError):
    """D.364: the gate was still running when the wait reached its ceiling: pending, not failed.

    NAMED FOR THE CONVENTION, NOT THE VERDICT: pep8-naming asks every exception for an Error
    suffix (N818); what it signals is pending, which is not a failure.

    RAISED, NOT EXITED: pr and pr:merge each end it as a pending envelope, exit 8 (D.372), so a
    slow runner never reads as a broken change.
    """

    code = "ERR_CHECKS_PENDING"

    def __init__(self, still_pending: tuple[str, ...], ceiling: int) -> None:
        self.still_pending = still_pending
        self.ceiling = ceiling
        named = ", ".join(still_pending) or "unknown"
        super().__init__(
            f"checks did not conclude within {ceiling}s; still pending: {named}",
            remediation=(
                "the gate is still running: run pr again, or pr:merge <number>, to keep waiting"
            ),
        )


def pending_outcome(command: str, pending: ChecksPendingError) -> CommandOutcome:
    """The envelope a pending gate ends as: outcome pending, exit 8, the still-running checks."""
    return CommandOutcome(
        command=command,
        outcome="pending",
        code="checks_pending",
        message=pending.message,
        data={
            "still_pending": list(pending.still_pending),
            "ceiling_seconds": pending.ceiling,
            "remediation": pending.remediation,
        },
    )


def wait_for_checks(deadline: float, number: int | None = None) -> PullRequest:
    """Poll until every check reports a conclusion.

    ONE LOOP, REPLACING A WATCH PHASE AND A SETTLE PHASE. The watch held a
    long-lived connection that dropped mid-gate; polling has none to lose. The
    two budgets are one budget, so the lag allowance can no longer silently
    absorb the wait for the gate itself.

    A FAILED POLL IS ONE THAT TOLD US NOTHING, not a verdict. Consecutive
    failures are counted so a blip is absorbed and a standing failure surfaces.
    """
    consecutive_failures = 0
    failures: list[str] = []
    last_seen: PullRequest | None = None
    progress = Progress()

    while time.monotonic() < deadline:
        observed = observe_pull_request(*_named(number))

        if isinstance(observed, PollFailure):
            consecutive_failures += 1
            failures.append(observed.reason)
            if consecutive_failures >= POLL_FAILURE_THRESHOLD:
                # THE CAUSES, OBSERVED, NOT A GUESS AT THEM (D.104).
                raise SystemExit(
                    f"could not read the pull request {consecutive_failures} times in a row, "
                    "a standing failure rather than a blip: " + "; ".join(failures)
                )
            print(
                f"poll failed ({consecutive_failures}/{POLL_FAILURE_THRESHOLD}): {observed.reason}",
                file=sys.stderr,
            )
            time.sleep(poll_delay())
            continue

        # RESET ON ANY GOOD POLL, so occasional blips never accumulate into a
        # false standing failure.
        consecutive_failures = 0
        failures.clear()
        last_seen = observed

        # RETURN ONLY ON A DECISION: every visible check green is not enough while
        # GitHub still reports the PR BLOCKED (D.19).
        if observed.is_terminal or readiness(observed).decision != "wait":
            return observed

        running = [c.name for c in observed.checks if c.conclusion is None]
        unregistered = [f"{name} (not registered)" for name in missing_checks(observed)]
        pending = ", ".join([*running, *unregistered])
        waiting_on = pending or f"GitHub reports the PR {observed.merge_state}"
        progress, line = report(progress, waiting_on, time.monotonic())
        if line is not None:
            print(line)
        time.sleep(poll_delay())

    # PENDING, NEVER FAILED (D.364): the gate has not concluded, so asking again later may merge.
    still_pending: tuple[str, ...] = ()
    if last_seen is not None:
        running = [c.name for c in last_seen.checks if c.conclusion is None]
        unregistered = [f"{name} (not registered)" for name in missing_checks(last_seen)]
        still_pending = (*running, *unregistered)
    raise ChecksPendingError(still_pending, CHECKS_COMPLETE_TIMEOUT)


def verify_checks(checks: tuple[Check, ...]) -> None:
    """Refuse unless every check concluded acceptably.

    THIS IS THE AUTHORIZATION STEP. The merge endpoint verifies nothing, so
    without this, merging synchronously would be strictly worse than the
    auto-merge it replaces.

    FAIL CLOSED: no checks at all is a refusal, not a pass. An empty rollup means
    either the workflow never ran or the query returned nothing, and treating
    "nothing to object to" as approval is how a gate becomes decoration.
    """
    if not checks:
        raise SystemExit("merge refused: no checks reported at all")

    unfinished = [c.name for c in checks if c.conclusion is None]
    if unfinished:
        raise SystemExit(f"merge refused: checks still running: {', '.join(unfinished)}")

    failing = [c.name for c in checks if c.conclusion not in PASSING_CONCLUSIONS]
    if failing:
        raise SystemExit(f"merge refused: unacceptable checks: {', '.join(failing)}")


def execute_merge(pr_number: int) -> MergeResult:
    """Merge synchronously and return the PARSED result.

    405 means not mergeable; 409 means the head branch moved since the checks
    ran. Both are real outcomes, and 409 is the one commonly missed.
    """
    response = subprocess.run(
        [
            "gh",
            "api",
            f"repos/{{owner}}/{{repo}}/pulls/{pr_number}/merge",
            "-X",
            "PUT",
            "-f",
            "merge_method=merge",
        ],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
    )
    if response.returncode != 0:
        raise SystemExit(f"merge request failed: {response.stderr.strip()}")

    return MergeResult.model_validate_json(response.stdout)


# THE QUEUE RUNS THE GATE AGAIN ON THE MERGED RESULT, behind whatever is ahead of it: an hour leaves
# room for a queue several deep while still ending a wait that nothing will answer.
QUEUE_TIMEOUT = 3600


def _graphql_answer(*fields: str) -> tuple[str | None, str]:
    """One gh GraphQL call: its answer, or None when gh could not answer, and what gh said."""
    result = subprocess.run(
        ["gh", "api", "graphql", *fields], capture_output=True, text=True, check=False, cwd=ROOT
    )
    return (result.stdout if result.returncode == 0 else None), result.stderr.strip()


def _graphql(*fields: str) -> str | None:
    """One gh GraphQL call; None, never a value, when gh could not answer (D.331)."""
    return _graphql_answer(*fields)[0]


def observe_queue(number: int) -> QueueTarget:
    """The pull request's node id and head, and whether its base requires the queue (D.331)."""
    answer = gh_read(
        "api", "graphql", *REPOSITORY, "-F", f"number={number}", "-f", f"query={QUEUE_QUERY}"
    )
    return _QueueAnswer.model_validate_json(answer).data.repository.pull_request


def enqueue(target: QueueTarget) -> None:
    """Put the pull request in the merge queue, pinned to the head the gate judged (D.331).

    expectedHeadOid makes GitHub refuse the entry if the head moved since. The method the queue
    lands it by is the ruleset's, declared MERGE and judged by check:ruleset, never chosen here.
    """
    answer, said = _graphql_answer(
        "-f", f"id={target.id}", "-f", f"head={target.head}", "-f", f"query={ENQUEUE_MUTATION}"
    )
    data = None if answer is None else _EnqueueAnswer.model_validate_json(answer).data
    if data is None or data.enqueued is None or data.enqueued.entry is None:
        # GITHUB'S OWN REASON (D.449): already queued, head moved and not mergeable read alike.
        reason = said or "GitHub gave no reason"
        raise SystemExit(f"the merge queue did not accept the head {target.head[:12]}: {reason}")


# GITHUB DROPS THE QUEUE ENTRY JUST BEFORE A QUEUED MERGE LANDS (D.335), so one open, unqueued
# poll can be a merge in flight; a removal is confirmed on the next consecutive poll.
REMOVAL_CONFIRMATIONS = 2


def removal(seen: _Merged) -> str:
    """The reason GitHub recorded for the latest removal from the merge queue (D.335)."""
    reasons = [node.reason for node in seen.removals.nodes if node.reason]
    return reasons[-1] if reasons else "GitHub recorded no reason"


def await_queued_merge(number: int) -> MergeCommit:
    """Poll until the queue merges the pull request, and return the commit it landed (D.331).

    A closed pull request is refused at once. One that leaves the queue unmerged is refused on a
    second consecutive poll, naming the reason GitHub recorded (D.335), never waited on to the
    deadline.
    """
    deadline = time.monotonic() + QUEUE_TIMEOUT
    failures = 0
    unqueued = 0
    while time.monotonic() < deadline:
        answer = _graphql(*REPOSITORY, "-F", f"number={number}", "-f", f"query={MERGED_QUERY}")
        if answer is None:
            failures += 1
            if failures >= POLL_FAILURE_THRESHOLD:
                raise SystemExit(f"could not read #{number} {failures} times in a row")
        else:
            failures = 0
            seen = _MergedAnswer.model_validate_json(answer).data.repository.pull_request
            if seen.state == "MERGED" and seen.merge_commit is not None:
                landed = seen.merge_commit
                parents = tuple(parent.oid for parent in landed.parents.nodes)
                return MergeCommit(oid=landed.oid, parents=parents)
            if seen.state == "CLOSED":
                raise SystemExit(f"#{number} was closed while queued, not merged")
            if seen.state == "OPEN" and not seen.in_queue:
                unqueued += 1
                if unqueued >= REMOVAL_CONFIRMATIONS:
                    named = removal(seen)
                    raise SystemExit(f"#{number} was removed from the merge queue: {named}")
            else:
                unqueued = 0
        time.sleep(poll_delay())
    raise SystemExit(f"#{number} was not merged by the queue within {QUEUE_TIMEOUT}s")


def verify_lineage(landed: MergeCommit, head: str) -> MergeCommit:
    """The landed commit is a merge keeping the gated head as a parent (D.297, D.331).

    A squash or rebase lands a commit whose single parent is the base, with the head's work
    copied under new ids: a rewrite, refused here even if the ruleset was changed beneath it.
    """
    if len(landed.parents) < 2 or head not in landed.parents:
        raise SystemExit(
            f"the queue landed {landed.oid[:12]} without {head[:12]} as a parent: lineage rewritten"
        )
    return landed


# THE GATE WORKFLOW A QUEUE'S REF IS DISPATCHED ON (D.518), as ci:dispatch dispatches a head.
GATE_WORKFLOW = "ci.yml"


class _RefObject(Reading):
    sha: str


class _QueueRef(Reading):
    model_config = ConfigDict(populate_by_name=True)

    ref: str
    target: _RefObject = Field(alias="object")


class _Runs(Reading):
    total_count: int


_QUEUE_REFS = TypeAdapter(tuple[_QueueRef, ...])


def dispatch_queue_gate(number: int, base: str, grace: float = CHECKS_APPEAR_TIMEOUT) -> bool:
    """Dispatch the gate on the merge queue's own ref when no run appears there (D.518).

    Where GitHub creates no merge_group run, the queue waits out its check timeout on a commit
    nothing gates. A run on the queue's commit, GitHub's or a dispatch's, is the gate: only when
    none has appeared within the grace is ci.yml dispatched from the base, once. True when this
    dispatched; False when a run was there, or no queue ref appeared to dispatch on.
    """
    prefix = f"gh-readonly-queue/{base}/pr-{number}-"
    deadline = time.monotonic() + CHECKS_APPEAR_TIMEOUT + grace
    first_seen: float | None = None
    while time.monotonic() < deadline:
        found = _QUEUE_REFS.validate_json(
            gh_read("api", f"repos/{{owner}}/{{repo}}/git/matching-refs/heads/{prefix}")
        )
        if found:
            ref = found[-1].ref.removeprefix("refs/heads/")
            runs_path = f"repos/{{owner}}/{{repo}}/actions/runs?head_sha={found[-1].target.sha}"
            if _Runs.model_validate_json(gh_read("api", runs_path)).total_count:
                return False
            now = time.monotonic()
            first_seen = now if first_seen is None else first_seen
            if now - first_seen >= grace:
                sha = found[-1].target.sha
                gh("workflow", "run", GATE_WORKFLOW, "--ref", base, "-f", f"head={sha}")
                print(f"no run on {ref}: dispatched the gate there")
                return True
        time.sleep(poll_delay())
    print(f"#{number}: no merge queue ref appeared to dispatch the gate on", file=sys.stderr)
    return False


class _Head(Reading):
    model_config = ConfigDict(populate_by_name=True)

    branch: str = Field(alias="headRefName")
    sha: str = Field(alias="headRefOid")
    base: str = Field(alias="baseRefName")


def dispatch_head_gate(number: int | None = None, grace: float = CHECKS_APPEAR_TIMEOUT) -> bool:
    """Dispatch the gate on a pull request's head when no gate run registers there (F.111).

    An app's check can register first and end the wait for checks to appear while the required
    quality gate never started. A dispatched run's own checks never count for a pull request, so
    the dispatched gate posts its verdict as the quality gate commit status instead (F.4). When
    no ci.yml run exists on the head commit after the grace, the base's ci.yml is dispatched for
    it, once (D.712), and that is reported.
    """
    named = () if number is None else (str(number),)
    head = _Head.model_validate_json(
        gh_read("pr", "view", *named, "--json", "headRefName,headRefOid,baseRefName")
    )
    runs_path = (
        f"repos/{{owner}}/{{repo}}/actions/workflows/{GATE_WORKFLOW}/runs?head_sha={head.sha}"
    )
    deadline = time.monotonic() + grace
    while not _Runs.model_validate_json(gh_read("api", runs_path)).total_count:
        if time.monotonic() >= deadline:
            gh("workflow", "run", GATE_WORKFLOW, "--ref", head.base, "-f", f"head={head.sha}")
            print(f"no gate run on {head.sha[:12]}: dispatched it from {head.base}")
            return True
        time.sleep(poll_delay())
    return False


def merge_when_green(number: int | None = None) -> MergeResult | None:
    """Observe, verify, act, observe the result.

    UNDER A REQUIRED MERGE QUEUE (D.331) THE ACT IS AN ENQUEUE: the direct merge is refused
    there with HTTP 405, and the outcome observed is the merge commit the queue lands.
    """
    if not wait_for_checks_to_register(time.monotonic() + CHECKS_APPEAR_TIMEOUT, *_named(number)):
        # A DROPPED EVENT REGISTERS NOTHING (F.123): a head with no check at all is the one most
        # in need of the gate, so it is dispatched there at once rather than given up on.
        dispatch_head_gate(number, grace=0.0)
    else:
        # AN APP'S CHECK IS NOT THE GATE (F.111): a head with no gate run gets one dispatched.
        dispatch_head_gate(number)

    observed = wait_for_checks(time.monotonic() + CHECKS_COMPLETE_TIMEOUT, *_named(number))
    if observed.is_terminal:
        print(f"PR #{observed.number} is already {observed.state}")
        return None

    verdict = readiness(observed)
    if verdict.decision == "refuse":
        raise SystemExit("merge refused: " + "; ".join(verdict.reasons))
    print(judged(observed))
    verify_checks(observed.checks)

    target = observe_queue(observed.number)
    if target.queued:
        if target.in_queue:
            print(f"#{observed.number} is already in the merge queue; waiting for the queue")
        else:
            enqueue(target)
            print(f"enqueued #{observed.number} at {target.head[:12]}; waiting for the queue")
        dispatch_queue_gate(observed.number, observed.base)
        landed = verify_lineage(await_queued_merge(observed.number), target.head)
        message = "merged by the merge queue as a merge commit"
        print(f"merged {landed.oid[:12]}: {message}")
        return MergeResult(merged=True, sha=landed.oid, message=message)

    result = execute_merge(observed.number)
    if not result.merged:
        raise SystemExit(f"PR #{observed.number} was not merged: {result.message}")

    print(f"merged {result.sha[:12]}: {result.message}")
    return result


# THE BASE A PULL REQUEST TARGETS, as git names the fetched copy of it (F.143).
BASE = "origin/develop"
# THE FETCH THAT BRINGS BASE UP TO ORIGIN (F.274): one named branch, which the remote's
# configured refspec maps onto BASE, so no count runs against what this clone last saw.
FETCH = ("fetch", "origin", "develop")
_AHEAD: TypeAdapter[int] = TypeAdapter(Annotated[int, Field(ge=0)])


def fetch_base(branch: str) -> CommandOutcome | None:
    """Fetch BASE before anything counts against it; a failed fetch is refused as data (F.274).

    The merge queue can land a branch while pr cannot read it. The BASE this clone last
    fetched then lacks that merge, the merged branch counts as ahead, and pr publishes it again.
    """
    fetched = git(*FETCH, cwd=ROOT)
    if fetched.returncode != 0:
        why = fetched.stderr.strip()
        return CommandOutcome.model_validate(
            {
                "command": "pr",
                "outcome": "refused",
                "code": "base_unfetched",
                "message": f"could not fetch {BASE} before counting what {branch} holds: {why}",
                "data": {"branch": branch, "base": BASE},
            }
        )
    return None


def commits_ahead() -> int:
    """How many commits HEAD holds that BASE lacks; a count git cannot give is raised (F.143)."""
    counted = git("rev-list", "--count", f"{BASE}..HEAD", cwd=ROOT)
    if counted.returncode != 0:
        raise SystemExit(f"could not count the commits ahead of {BASE}: {counted.stderr.strip()}")
    try:
        return _AHEAD.validate_strings(counted.stdout.strip())
    except ValidationError as unread:
        raise SystemExit(f"git gave no commit count ahead of {BASE}: {unread}") from unread


def head_message() -> tuple[str, str]:
    """The subject and body that name a new pull request (D.236, F.143).

    Read from the branch's own commits, the range BASE..HEAD: its newest commit that is not a
    merge, else its newest commit. gh pr create --fill reads non-merge commits only, so a
    back-merge branch had nothing to read; HEAD alone named a branch with nothing ahead after
    the last commit develop brought in.
    """
    for merges in (("--no-merges",), ()):
        shown = git("log", "-1", *merges, "--format=%s%n%b", f"{BASE}..HEAD", cwd=ROOT)
        if shown.returncode != 0:
            raise SystemExit(f"could not read the branch's commits: {shown.stderr.strip()}")
        if shown.stdout.strip():
            subject, _, body = shown.stdout.partition("\n")
            return subject.strip(), body.strip()
    raise SystemExit(f"no commit of this branch is ahead of {BASE} to name the pull request")


# A NULL PACKET EVERY 30 SECONDS, GIVING UP AFTER FOUR UNANSWERED (D.112): git push opens its ssh
# connection, then runs the ~97-second pre-push gate while that connection sits idle.
KEEPALIVE = ("-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=4")


def _ssh_command(environ: Mapping[str, str]) -> str:
    """The ssh git would use -- GIT_SSH_COMMAND, else core.sshCommand, else ssh -- kept alive."""
    base = environ.get("GIT_SSH_COMMAND", "")
    if not base:
        # GLOBAL OR SYSTEM ONLY (D.160): the repository's own config never names the program run.
        found = git("config", "--global", "--get", "core.sshCommand", cwd=ROOT)
        if found.returncode != 0:
            found = git("config", "--system", "--get", "core.sshCommand", cwd=ROOT)
        base = found.stdout.strip() if found.returncode == 0 else ""
    return " ".join([base or "ssh", *KEEPALIVE])


def _push_env() -> dict[str, str]:
    """The publication's push keeps its ssh connection alive (D.112); publish scrubs the rest."""
    return {"GIT_SSH_COMMAND": _ssh_command(os.environ)}


# THE PUBLICATION'S SEAM (D.174). Tests replace this name in pr, and conftest refuses it in every
# test that does not, so no test reaches a real remote through pr.
_publish = publish


def main() -> int:
    branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=ROOT).stdout.strip()
    if branch in PROTECTED:
        raise SystemExit(f"refusing: on protected branch {branch!r}; work on a feature branch")

    # GATED, LEASED, READ BACK (D.173, D.174): the snapshot is gated before anything connects,
    # and the push skips the pre-push hook only under a live exemption in contracts/exemptions.
    # NOTHING AHEAD, NOTHING TO GATE (F.143): a branch holding no commit develop lacks has no
    # pull request to open, so it is refused before the gate spends minutes on it.
    # FETCHED BEFORE COUNTED (F.274): the count reads BASE as origin holds it now.
    unfetched = fetch_base(branch)
    if unfetched is not None:
        print(unfetched.model_dump_json(indent=2))
        return unfetched.exit_code
    if not commits_ahead():
        nothing = CommandOutcome.model_validate(
            {
                "command": "pr",
                "outcome": "refused",
                "code": "nothing_ahead",
                "message": f"{branch} holds no commit that {BASE} lacks; nothing to publish",
                "data": {"branch": branch, "base": BASE},
            }
        )
        print(nothing.model_dump_json(indent=2))
        return nothing.exit_code
    print(f"gating a snapshot of {branch}, then publishing it", file=sys.stderr)
    published = _publish(ROOT, branch, extra_env=_push_env())
    if published.outcome != "succeeded":
        # A PUBLICATION THAT DID NOT SUCCEED ENDS AS DATA, NEVER A TRACEBACK (D.111).
        outcome = CommandOutcome.model_validate(
            {
                "command": "pr",
                "outcome": "failed",
                "code": "push_failed",
                "message": published.reason,
                "data": published.model_dump(mode="json"),
            }
        )
        print(outcome.model_dump_json(indent=2))
        return outcome.exit_code

    # AN EXISTING PR IS THE NORMAL CASE, NOT A FAILURE. Pushing a fix to a branch
    # that already has one is what happens after every correction; calling
    # `gh pr create` unconditionally killed the task before it watched anything.
    existing = gh_read(
        "pr",
        "list",
        "--head",
        branch,
        "--state",
        "open",
        "--json",
        "number",
        "--jq",
        ".[0].number // empty",
    ).strip()

    if existing:
        print(f"reusing open PR #{existing}")
    else:
        # FROM THE BRANCH'S OWN COMMITS, NEVER --fill (D.236, F.143): --fill reads non-merge
        # commits only, and HEAD alone can be a commit develop brought in.
        title, body = head_message()
        gh("pr", "create", "--base", "develop", "--head", branch, "--title", title, "--body", body)

    print(f"opened {pr_state().url}\n")
    # A GATE STILL RUNNING AT THE CEILING ENDS PENDING, NEVER FAILED (D.364).
    try:
        merge_when_green()
    except ChecksPendingError as pending:
        held = pending_outcome("pr", pending)
        print(held.model_dump_json(indent=2))
        return held.exit_code

    final = pr_state()
    if not final.is_merged:
        raise SystemExit(f"PR #{final.number} is {final.state}, not MERGED.")

    print(f"\nPR #{final.number} merged. next: mise run sync")
    return 0


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
