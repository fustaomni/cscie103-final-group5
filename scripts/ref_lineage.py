# scripts/ref_lineage.py
"""hook:ref-lineage and hook:no-rebase -- git refuses a local lineage rewrite (D.500).

WHY: D.297 judges only what scripts run, and D.301 only what leaves by a push. git calls
reference-transaction for every ref update any command makes, its state as the argument and
one "<old> <new> <ref>" line per update on stdin; a non-zero exit while prepared aborts the
whole transaction. pre-rebase runs before a rebase starts, so refusing there starts none.

OBSERVED, NEVER CONCLUDED: only branches and tags are judged, and only while prepared. Each
update is a creation, a forward move or a rewrite by git merge-base --is-ancestor, or a
deletion whose tip origin/develop or another ref still holds or not. runs.ref_lineage decides.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, TextIO

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "ref_lineage"
POLICY = ROOT / "policies" / "runs" / "ref_lineage"
ENTRYPOINT = "data.runs.ref_lineage.deny"
JUDGED = ("refs/heads/", "refs/tags/")
BASE = "refs/remotes/origin/develop"
PREPARED = "prepared"
# pack-refs prunes a loose ref it has just packed; only that command's own prune is a move (D.511).
PACKING = "pack-refs"
ANCESTORS = 32

Kind = Literal["create", "forward", "rewrite", "kept_delete", "lost_delete", "unknown"]


class RefChange(Contract):
    """One branch or tag update git queued, and what it does to that ref's history."""

    ref: str
    old: str
    new: str
    kind: Kind


class RefTransaction(Contract):
    """ref-transaction/v1: one transaction's branch and tag updates, or a rebase about to start."""

    contract: Literal["ref-transaction/v1"] = "ref-transaction/v1"
    state: str
    rebase: bool = False
    updates: tuple[RefChange, ...]


def _zero(sha: str) -> bool:
    return set(sha) == {"0"}


def _subcommand(argv: Sequence[str]) -> str | None:
    """The git subcommand an argv runs, past git's own options; None for another program."""
    if not argv or Path(argv[0]).name != "git":
        return None
    index = 1
    while index < len(argv) and argv[index].startswith("-"):
        index += 2 if argv[index] in ("-c", "-C") else 1
    return argv[index] if index < len(argv) else None


def _ancestry() -> tuple[tuple[str, ...], ...]:
    """Each ancestor's argv, nearest first, read with ps: bounded and cycle-guarded (D.511)."""
    chain: list[tuple[str, ...]] = []
    seen: set[int] = set()
    current = os.getppid()
    while current > 1 and current not in seen and len(chain) < ANCESTORS:
        seen.add(current)
        found = subprocess.run(
            ["ps", "-o", "ppid=,args=", "-p", str(current)],
            capture_output=True,
            text=True,
            check=False,
        )
        fields = found.stdout.split()
        if found.returncode != 0 or len(fields) < 2 or not fields[0].isdigit():
            break
        chain.append(tuple(fields[1:]))
        current = int(fields[0])
    return tuple(chain)


def _packing(ancestors: Sequence[Sequence[str]]) -> bool:
    return any(_subcommand(argv) == PACKING for argv in ancestors)


def _packed(root: Path, ref: str, tip: str) -> bool:
    """Whether packed-refs holds ref at tip, as pack-refs leaves it before pruning (D.511)."""
    where = git("rev-parse", "--path-format=absolute", "--git-path", "packed-refs", cwd=root)
    if where.returncode != 0:
        return False
    path = Path(where.stdout.strip())
    if not path.is_file():
        return False
    return f"{tip} {ref}" in path.read_text(encoding="utf-8").splitlines()


def _ancestor(root: Path, older: str, newer: str) -> bool | None:
    """Whether older is an ancestor of newer, or None when git cannot tell."""
    found = git("merge-base", "--is-ancestor", "--end-of-options", older, newer, cwd=root)
    return {0: True, 1: False}.get(found.returncode)


def _kept(root: Path, ref: str, tip: str) -> bool | None:
    """Whether origin/develop, or any ref but the one deleted, still holds tip."""
    if _ancestor(root, tip, BASE) is True:
        return True
    held = git("for-each-ref", f"--contains={tip}", "--format=%(refname)", cwd=root)
    if held.returncode != 0:
        return None
    return any(name != ref for name in held.stdout.split())


def _kind(root: Path, ref: str, old: str, new: str, packing: bool = False) -> Kind:
    if _zero(old):
        return "create"
    if _zero(new):
        # A PRUNE BY pack-refs (D.511): packed-refs already holds the ref at this commit.
        if packing and _packed(root, ref, old):
            return "kept_delete"
        kept = _kept(root, ref, old)
        if kept is None:
            return "unknown"
        return "kept_delete" if kept else "lost_delete"
    forward = _ancestor(root, old, new)
    if forward is None:
        return "unknown"
    return "forward" if forward else "rewrite"


def observe(root: Path, state: str, lines: Sequence[str], packing: bool = False) -> RefTransaction:
    """Every branch and tag update git queued, each with what it does to its history."""
    updates: list[RefChange] = []
    for line in lines:
        fields = line.split()
        if not fields:
            continue
        if len(fields) != 3:
            updates.append(RefChange(ref=line, old="", new="", kind="unknown"))
            continue
        old, new, ref = fields
        if ref.startswith(JUDGED):
            kind = _kind(root, ref, old, new, packing)
            updates.append(RefChange(ref=ref, old=old, new=new, kind=kind))
    return RefTransaction(state=state, updates=tuple(updates))


def judge(
    root: Path,
    state: str,
    lines: Sequence[str],
    *,
    ancestry: Sequence[Sequence[str]] | None = None,
) -> Decision:
    """The transaction's branch and tag updates, judged by runs.ref_lineage while prepared."""
    packing = _packing(_ancestry() if ancestry is None else ancestry)
    observed = observe(root, state, lines if state == PREPARED else (), packing)
    return decide(evaluate(observed, SUBJECT, POLICY, ENTRYPOINT))


def judge_rebase(root: Path) -> Decision:
    """A rebase about to start, judged by runs.ref_lineage: every one is refused."""
    seen = observe(root, "pre-rebase", ())
    observed = RefTransaction(state=seen.state, rebase=True, updates=seen.updates)
    return decide(evaluate(observed, SUBJECT, POLICY, ENTRYPOINT))


def main(argv: Sequence[str] | None = None, stream: TextIO | None = None) -> int:
    """hook:ref-lineage <state>, git's lines on stdin; hook:no-rebase passes --rebase."""
    args = list(sys.argv[1:] if argv is None else argv)
    # PRE-REBASE HANDS NOTHING ON STDIN, so only the transaction hook reads it, and always does.
    if args[:1] == ["--rebase"]:
        command = "hook:no-rebase"
        seen = observe(ROOT, "pre-rebase", ())
        observed = RefTransaction(state=seen.state, rebase=True, updates=seen.updates)
    else:
        command = "hook:ref-lineage"
        state = args[0] if args else ""
        lines = (stream or sys.stdin).read().splitlines()
        observed = observe(ROOT, state, lines if state == PREPARED else (), _packing(_ancestry()))
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    allowed = decision.action == "proceed"
    code = "lineage_kept" if allowed else refusal_code(decision, "lineage_refused")
    message = reasons(found) or f"{len(observed.updates)} ref update(s), none rewriting lineage"
    data = observed.model_dump(mode="json")
    return enforce(announce(command, decision, code, message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
