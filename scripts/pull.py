# scripts/pull.py
"""pull -- fast-forward the current feature branch from its upstream, and refuse anything else.

PORTED FROM cs1090a-data-science's pull (DS.29, D.344), written there after a feature branch sat
17 commits behind its own remote, unseen. Its rules are kept, each from an incident: tracked
changes block a fast-forward and untracked files do not, since git refuses by itself when one
would be overwritten; a branch with no upstream has nothing to fast-forward from; a branch ahead
of its remote is refused, because a plain pull would invent a merge commit nobody asked for; and
it never rebases, since every branch it touches is pushed.

ADAPTED, FIRST-CLASS. The upstream task was a shell block with no proofs; here the decision is
the spine's and every refusal has a code. develop and main are refused, naming sync, which also
prunes and follows the lock. Only the upstream's own branch is fetched, and only once nothing
already rules the run out. A fast-forward that changed uv.lock brings the environment with it,
through the same env_sync.follow_lock sync uses, and a failure after the decision is reported
as failed, never as a success carrying an error.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import JsonValue, NonNegativeInt

from command_outcome import CommandOutcome, announce
from contract_base import Contract
from env_sync import environment_denials, follow_lock
from gitenv import git
from repo_state import PROTECTED_BRANCHES
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "pull"
SUBJECT = "pull"
POLICY = ROOT / "policies" / "runs" / "pull"
ENTRYPOINT = "data.runs.pull.deny"


class PullObservation(Contract):
    """pull-observation/v1: the current branch against its upstream, as git reports it."""

    CONTRACT_ID: ClassVar[str] = "pull-observation/v1"

    contract: Literal["pull-observation/v1"] = "pull-observation/v1"
    branch: str
    protected: bool
    tracked_dirty: bool
    upstream: str
    fetched: bool
    detail: str
    ahead: NonNegativeInt
    behind: NonNegativeInt


def _git(root: Path, *args: str) -> tuple[int, str, str]:
    done = git(*args, cwd=root)
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def observe(root: Path) -> PullObservation:
    """The branch, its cleanliness and its upstream; then, if it may go on, how far apart."""
    _, branch, _ = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    branch = "" if branch == "HEAD" else branch
    _, status, _ = _git(root, "status", "--porcelain=v1", "--untracked-files=no")
    code, upstream, _ = _git(
        root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"
    )
    upstream = upstream if code == 0 and branch else ""
    fetched, detail, ahead, behind = True, "", 0, 0
    if upstream and branch not in PROTECTED_BRANCHES and not status:
        remote, _, name = upstream.partition("/")
        code, _, error = _git(root, "fetch", "--quiet", remote, name)
        counts = ""
        if code == 0:
            code, counts, error = _git(
                root, "rev-list", "--left-right", "--count", "HEAD...@{upstream}"
            )
        if code != 0:
            fetched, detail = False, error
        else:
            left, right = counts.split()
            ahead, behind = int(left), int(right)
    return PullObservation(
        branch=branch,
        protected=branch in PROTECTED_BRANCHES,
        tracked_dirty=bool(status),
        upstream=upstream,
        fetched=fetched,
        detail=detail,
        ahead=ahead,
        behind=behind,
    )


def _failed(code: str, message: str, data: dict[str, JsonValue]) -> int:
    """An effect that failed after the decision: failed, with its own code."""
    outcome = CommandOutcome.model_validate(
        {"command": COMMAND, "outcome": "failed", "code": code, "message": message, "data": data}
    )
    print(json.dumps(outcome.model_dump(), indent=2))
    return outcome.exit_code


def main(root: Path = ROOT) -> int:
    """Fast-forward, or say why not, judged on the spine before anything moves."""
    observed = observe(root)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "pull_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    branch, upstream, behind = observed.branch, observed.upstream, observed.behind
    data: dict[str, JsonValue] = {"branch": branch, "upstream": upstream, "behind": behind}
    if observed.behind == 0:
        message = f"{branch} is level with {upstream}"
        return enforce(announce(COMMAND, decision, "already_level", message, data))
    _, before, _ = _git(root, "rev-parse", "HEAD")
    merged, _, error = _git(root, "merge", "--ff-only", "@{upstream}")
    if merged != 0:
        return _failed("fast_forward_refused", f"git refused the fast-forward: {error}", data)
    problems = environment_denials(follow_lock(root, before))
    if problems:
        return _failed("environment_not_followed", "; ".join(problems), data)
    message = f"{branch} fast-forwarded {behind} commit(s) to {upstream}"
    return enforce(announce(COMMAND, decision, "fast_forwarded", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
