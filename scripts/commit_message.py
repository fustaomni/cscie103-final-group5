# scripts/commit_message.py
"""commit:message -- a commit message carries only the trailers contracts/trailers.toml declares.

D.540. THE DECLARATION AND THE DECISION LIVE APART: contracts/trailers.toml says which trailer
keys may appear and which co-authors are collaborators; policies/runs/commit_message decides.

TRAILERS ARE READ BY GIT, NOT BY A REGEX: interpret-trailers --parse for the message the
commit-msg hook holds, and git log's trailer placeholder over a range, as pre-push and CI judge
saved commits, including any made with --no-verify.
"""

from __future__ import annotations

import re
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import JsonValue

from command_outcome import announce
from contract_base import Contract, from_document
from gitenv import git
from nix_remediation import ActionableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
DECLARATION = ROOT / "contracts" / "trailers.toml"
COMMAND = "commit:message"
SUBJECT = "commit_messages"
POLICY = ROOT / "policies" / "runs" / "commit_message"
ENTRYPOINT = "data.runs.commit_message.deny"
USAGE = "usage: commit:message <message-file> | --range <revision>"
FIELD, RECORD, PAIR = "\x1f", "\x1e", "\x1d"
FORMAT = "%H%x1f%s%x1f%(trailers:only,unfold,separator=%x1d)%x1e"
ADDRESS = re.compile(r"<([^<>]+)>")


class Trailer(Contract):
    """One trailer as git parsed it, with the address a co-author line names, if any."""

    key: str
    value: str
    address: str


class MessageTrailers(Contract):
    """One commit message, saved or held by the hook, and its trailer block."""

    sha: str
    subject: str
    trailers: tuple[Trailer, ...]
    # BROUGHT IN BY A MERGE (D.561): not on the branch's own first-parent line, so it came from
    # history the branch did not author, as an old clone's would.
    merged: bool = False


class TrailerDeclaration(Contract):
    """trailers/v2: the trailer keys a message may carry; any other key is refused (D.552)."""

    contract: Literal["trailers/v2"] = "trailers/v2"
    keys: tuple[str, ...]


class CommitMessages(Contract):
    """commit-message/v2: the observed messages and the trailers/v2 declaration (D.552)."""

    contract: Literal["commit-message/v2"] = "commit-message/v2"
    source: str
    declared: TrailerDeclaration
    commits: tuple[MessageTrailers, ...]


class UnobservedError(ActionableError):
    """git could not show what the hook or the range holds: the verdict halts, never passes."""

    code = "ERR_COMMIT_MESSAGE_UNOBSERVED"


def trailer(line: str) -> Trailer:
    key, _, value = line.partition(":")
    found = ADDRESS.search(value)
    return Trailer(key=key.strip(), value=value.strip(), address=found.group(1) if found else "")


def declaration(path: Path = DECLARATION) -> TrailerDeclaration:
    return from_document(TrailerDeclaration, tomllib.loads(path.read_text(encoding="utf-8")))


def observe_message(message: Path, repo: Path) -> tuple[MessageTrailers, ...]:
    """The message the commit-msg hook holds, its trailers as interpret-trailers parses them."""
    parsed = git("interpret-trailers", "--parse", "--", str(message), cwd=repo)
    if parsed.returncode != 0:
        raise UnobservedError(
            f"git interpret-trailers failed: {parsed.stderr.strip()}",
            remediation="name the message file git hands the commit-msg hook",
        )
    lines = message.read_text(encoding="utf-8").splitlines()
    return (
        MessageTrailers(
            sha="(uncommitted)",
            subject=lines[0] if lines else "",
            trailers=tuple(trailer(line) for line in parsed.stdout.splitlines() if line.strip()),
        ),
    )


# THE ONE SELECTOR A CALLER MAY NAME (D.267): every ref, as history:scrub reads it. git refuses
# a pseudo-option after --end-of-options, so it is allowlisted here, matched exactly; any other
# value is a revision, and reaches git only after the end of its options.
EVERY_REF = "--all"


def observe_range(revision: str, repo: Path) -> tuple[MessageTrailers, ...]:
    """Every saved commit in a revision or range, its trailers as git log parses them."""
    if revision == EVERY_REF:
        shown = git("log", f"--format={FORMAT}", EVERY_REF, cwd=repo)
    else:
        shown = git("log", f"--format={FORMAT}", "--end-of-options", revision, cwd=repo)
    if shown.returncode != 0:
        raise UnobservedError(
            f"git log {revision} failed: {shown.stderr.strip()}",
            remediation="name a revision or range this checkout holds, as origin/develop..HEAD",
        )
    if revision == EVERY_REF:
        walked = git("rev-list", "--first-parent", EVERY_REF, cwd=repo)
    else:
        walked = git("rev-list", "--first-parent", "--end-of-options", revision, cwd=repo)
    if walked.returncode != 0:
        raise UnobservedError(
            f"git rev-list {revision} failed: {walked.stderr.strip()}",
            remediation="name a revision or range this checkout holds, as origin/develop..HEAD",
        )
    own = frozenset(walked.stdout.split())
    commits: list[MessageTrailers] = []
    for record in shown.stdout.split(RECORD):
        record = record.strip("\n")
        if not record:
            continue
        sha, subject, block = record.split(FIELD)
        pairs = tuple(trailer(line) for line in block.split(PAIR) if line.strip())
        merged = sha not in own
        commits.append(MessageTrailers(sha=sha, subject=subject, trailers=pairs, merged=merged))
    return tuple(commits)


def main(argv: Sequence[str] | None = None, *, repo: Path = ROOT) -> int:
    """commit:message -- a message file, or --range <revision> over saved commits."""
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if len(args) == 2 and args[0] == "--range":
            source, commits = args[1], observe_range(args[1], repo)
        elif len(args) == 1:
            source, commits = "message", observe_message(Path(args[0]), repo)
        else:
            raise UnobservedError(USAGE, remediation="pass one message file, or --range <revision>")
    except UnobservedError as why:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, why.message)
        return enforce(announce(COMMAND, stopped, "trailers_unobserved", why.message, {}))
    observed = CommitMessages(source=source, declared=declaration(), commits=commits)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data: dict[str, JsonValue] = {"source": source, "commits": len(commits)}
    if decision.action != "proceed":
        code = refusal_code(decision, "trailers_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = f"{len(commits)} message(s), every trailer declared"
    return enforce(announce(COMMAND, decision, "trailers_declared", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
