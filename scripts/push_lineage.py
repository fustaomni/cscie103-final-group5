# scripts/push_lineage.py
"""hook:fast-forward -- the pre-push hook refuses a ref update that is not a fast-forward (D.301).

WHY: a rewrite made by hand, outside every governed task, still has to leave this machine by a
push. git hands the pre-push hook one line per ref on stdin: local ref, local sha, remote ref,
remote sha. A push that replaces commits others already hold is refused before it connects.

OBSERVED, NEVER CONCLUDED: each update's ancestry is recorded as git reports it. new when the
remote sha is all zeros, delete when the local sha is, contained or not_contained from
git merge-base --is-ancestor, and unknown for any other answer, such as a remote commit this
clone has not fetched, or a line that is not four fields. runs.push_lineage decides.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, TextIO

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "push_lineage"
POLICY = ROOT / "policies" / "runs" / "push_lineage"
ENTRYPOINT = "data.runs.push_lineage.deny"
# F.222: lefthook hands git's ref lines to this job alone, so it leaves them for hook:gate.
SCOPE = ROOT / ".artifacts" / "pre-push" / "updates.json"

Ancestry = Literal["new", "delete", "contained", "not_contained", "unknown"]
ANSWERS: dict[int, Ancestry] = {0: "contained", 1: "not_contained"}


class RefUpdate(Contract):
    """One ref a push would update, and how its remote commit relates to the local one."""

    local_ref: str
    local_sha: str
    remote_ref: str
    remote_sha: str
    ancestry: Ancestry


class PushUpdates(Contract):
    """push-updates/v1: every ref update a push would make, as git announced it."""

    contract: Literal["push-updates/v1"] = "push-updates/v1"
    updates: tuple[RefUpdate, ...]


def _ancestry(root: Path, local: str, remote: str) -> Ancestry:
    if set(remote) == {"0"}:
        return "new"
    if set(local) == {"0"}:
        return "delete"
    found = git("merge-base", "--is-ancestor", "--end-of-options", remote, local, cwd=root)
    return ANSWERS.get(found.returncode, "unknown")


def _update(root: Path, line: str) -> RefUpdate:
    fields = line.split()
    if len(fields) != 4:
        return RefUpdate(
            local_ref=line, local_sha="", remote_ref="", remote_sha="", ancestry="unknown"
        )
    local_ref, local_sha, remote_ref, remote_sha = fields
    return RefUpdate(
        local_ref=local_ref,
        local_sha=local_sha,
        remote_ref=remote_ref,
        remote_sha=remote_sha,
        ancestry=_ancestry(root, local_sha, remote_sha),
    )


def observe(root: Path, lines: Sequence[str]) -> PushUpdates:
    """Every ref update git announced, each with its observed ancestry."""
    return PushUpdates(updates=tuple(_update(root, line) for line in lines if line.strip()))


def judge(root: Path, lines: Sequence[str]) -> Decision:
    """The ref updates, judged by runs.push_lineage."""
    return decide(evaluate(observe(root, lines), SUBJECT, POLICY, ENTRYPOINT))


def main(stream: TextIO | None = None) -> int:
    """Read git's ref lines from stdin, and refuse any update that is not a fast-forward."""
    updates = observe(ROOT, (stream or sys.stdin).read().splitlines())
    if stream is None:
        SCOPE.parent.mkdir(parents=True, exist_ok=True)
        SCOPE.write_text(updates.model_dump_json(), encoding="utf-8")
    found = evaluate(updates, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    allowed = decision.action == "proceed"
    code = "push_allowed" if allowed else refusal_code(decision, "push_refused")
    message = reasons(found) or f"{len(updates.updates)} ref update(s), every one a fast-forward"
    data = updates.model_dump(mode="json")
    return enforce(announce("hook:fast-forward", decision, code, message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
