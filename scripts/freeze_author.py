# scripts/freeze_author.py
"""The code freeze is enforced before merge, not only in GitHub settings (F.182).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is who opened the change CI
is gating: a pull request's author, or for a merge-queue entry the author of the pull request
its gh-readonly-queue ref names. freeze-author/v1 carries it beside contracts/freeze.toml, the
releaser's login from the RELEASER_LOGIN variable and the declared collaborators, and
runs.freeze_author decides. No member is named in the repository.
"""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import ClassVar, Literal

from bounded import Exited, run
from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "freeze_author"
POLICY_DIR = "policies/runs/freeze_author"
ENTRYPOINT = "data.runs.freeze_author.deny"
FREEZE = "contracts/freeze.toml"
COLLABORATORS = "contracts/collaborators.toml"
COMMAND = "freeze-author:gate"
RELEASER = "RELEASER_LOGIN"
GH_DEADLINE = 60.0
# A MERGE GROUP CARRIES NO PULL REQUEST AUTHOR: its head ref names the pull request instead.
QUEUE_REF = re.compile(r"^(?:refs/heads/)?gh-readonly-queue/.+/pr-(?P<number>[0-9]+)-[0-9a-f]{40}$")

Lookup = Callable[[int], str]


class Freeze(Contract):
    """freeze/v1: contracts/freeze.toml -- whether the freeze holds, the releaser role, the bots."""

    CONTRACT_ID: ClassVar[str] = "freeze/v1"
    contract: Literal["freeze/v1"] = "freeze/v1"
    holds: bool
    releaser_role: str
    bots: tuple[str, ...]


class Collaborator(Contract):
    """One declared collaborator and the permission contracts/collaborators.toml gives them."""

    github: str
    permission: str


class FreezeAuthor(Contract):
    """freeze-author/v1: the change's author beside the freeze, the releaser and the bots."""

    CONTRACT_ID: ClassVar[str] = "freeze-author/v1"
    contract: Literal["freeze-author/v1"] = "freeze-author/v1"
    holds: bool
    releaser: str
    bots: tuple[str, ...]
    event: str
    author: str
    collaborators: tuple[Collaborator, ...]


class _Declared(Reading):
    """contracts/collaborators.toml, parsed straight into a model, never indexed raw."""

    collaborators: tuple[Collaborator, ...] = ()


class _User(Reading):
    login: str


class _PullRequest(Reading):
    user: _User


class _MergeGroup(Reading):
    head_ref: str


class _Event(Reading):
    """The GitHub event payload, read for the two events that gate a merge."""

    pull_request: _PullRequest | None = None
    merge_group: _MergeGroup | None = None


class _Author(Reading):
    login: str


class _Viewed(Reading):
    author: _Author


def queue_pull_number(ref: str) -> int | None:
    """The pull request a gh-readonly-queue/<base>/pr-<n>-<sha> ref names, or None."""
    found = QUEUE_REF.match(ref)
    return int(found["number"]) if found else None


def _pull_author(number: int) -> str:
    """The author GitHub records for a pull request, read through gh as JSON."""
    # BOUNDED (safe_exec ratchet): gh runs through bounded.run, with a deadline, never raw.
    asked = ["gh", "pr", "view", str(number), "--json", "author"]
    result = run(asked, deadline=GH_DEADLINE, cwd=ROOT)
    ended = result.termination
    if not isinstance(ended, Exited) or ended.code != 0:
        raise ValueError(f"gh pr view {number} gave no author")
    return _Viewed.model_validate_json(result.stdout).author.login


def author(event_name: str, payload: Mapping[str, object], lookup: Lookup = _pull_author) -> str:
    """Who opened the change being gated; empty when the event gates no pull request."""
    read = _Event.model_validate(payload)
    if event_name == "pull_request" and read.pull_request is not None:
        return read.pull_request.user.login
    if event_name == "merge_group" and read.merge_group is not None:
        number = queue_pull_number(read.merge_group.head_ref)
        if number is None:
            raise ValueError(f"{read.merge_group.head_ref} names no pull request")
        return lookup(number)
    return ""


def observe(
    root: Path = ROOT, env: Mapping[str, str] | None = None, lookup: Lookup = _pull_author
) -> FreezeAuthor:
    """The gated change's author beside the freeze and the collaborators this checkout declares."""
    environ = os.environ if env is None else env
    freeze = from_document(Freeze, tomllib.loads((root / FREEZE).read_text(encoding="utf-8")))
    text = (root / COLLABORATORS).read_text(encoding="utf-8")
    declared = _Declared.model_validate(tomllib.loads(text))
    event_name = environ.get("GITHUB_EVENT_NAME", "")
    path = environ.get("GITHUB_EVENT_PATH", "")
    # PARSED STRAIGHT INTO A MODEL (ERR_PARSE_RAW): only the fields author() reads are kept.
    event_text = Path(path).read_text(encoding="utf-8") if path else "{}"
    payload = _Event.model_validate_json(event_text).model_dump(mode="json")
    return FreezeAuthor(
        holds=freeze.holds,
        releaser=environ.get(RELEASER, ""),
        bots=freeze.bots,
        event=event_name,
        author=author(event_name, payload, lookup),
        collaborators=declared.collaborators,
    )


def judge(observed: FreezeAuthor, *, policy: Path | None = None) -> tuple[Decision, str]:
    """runs.freeze_author's decision over the gated change."""
    found = evaluate(observed, SUBJECT, policy or ROOT / POLICY_DIR, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, FreezeAuthor, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "freeze_author_invalid", reasons(rejected), {}))


def main(
    *, root: Path = ROOT, env: Mapping[str, str] | None = None, lookup: Lookup = _pull_author
) -> int:
    """Judge the gated change's author against the freeze, refusing what cannot be read."""
    try:
        observed = observe(root, env, lookup)
    except (OSError, ValueError, KeyError) as failure:
        return _unjudged(f"{FREEZE}, {COLLABORATORS} or the event cannot be read: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "freeze_author_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "only the releaser or the README refresh's bot changes the code while it is frozen"
    return enforce(announce(COMMAND, decision, "freeze_author_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
