# scripts/history_remap.py
"""history:remap -- move each HISTORY citation to the commit a rewrite made of it (D.637).

A trailer-only rewrite keeps every commit's tree and author line, so a cited commit is paired
with the one commit on the rewritten history that shares both, and its citation is rewritten
at its own length. commit-map/v1 records every pair; runs.history_remap refuses a citation
with no match or more than one, and the trace is written only when it proceeds and --yes is
given.
"""

from __future__ import annotations

import argparse
import re
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from nix_remediation import ActionableError
from plan_models import PlanTrace
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "history_remap"
POLICY = ROOT / "policies" / "runs" / "history_remap"
ENTRYPOINT = "data.runs.history_remap.deny"
SOURCE = "history:remap"
TRACE = ROOT / "context" / "plan-trace.toml"
KEY = "--format=%H %T %an <%ae> %ad"
CITATION = re.compile(r'(source = "HISTORY", ref = )"([0-9a-f]+)"')


class RemapError(ActionableError):
    """history:remap could not read a history it needs."""

    code = "ERR_HISTORY_REMAP_UNOBSERVED"


class Pair(Contract):
    """A cited commit, as the trace writes it, and the commit a rewrite made of it."""

    cited: str
    rewrite: str


class CommitMap(Contract):
    """commit-map/v1: each HISTORY citation paired with its rewrite, or why it could not be."""

    CONTRACT_ID: ClassVar[str] = "commit-map/v1"

    contract: Literal["commit-map/v1"] = "commit-map/v1"
    pairs: tuple[Pair, ...]
    unmatched: tuple[str, ...]
    ambiguous: tuple[str, ...]


def cited(text: str) -> tuple[str, ...]:
    """Every HISTORY citation the trace makes, once each, in the order it makes them."""
    trace = PlanTrace.model_validate(tomllib.loads(text), strict=False)
    refs = (candidate.ref for candidate in trace.candidates if candidate.source == "HISTORY")
    return tuple(dict.fromkeys(refs))


def _index(repo: Path, new: str) -> dict[str, tuple[str, ...]]:
    """Each commit the rewritten history holds, by its tree and author line."""
    listed = git("log", KEY, "--date=raw", "--end-of-options", new, cwd=repo)
    if listed.returncode != 0:
        raise RemapError(
            f"{new} is not a history git can read: {listed.stderr.strip()}",
            remediation="name the rewritten history with --new",
        )
    index: dict[str, tuple[str, ...]] = {}
    for line in listed.stdout.splitlines():
        sha, key = line.split(" ", 1)
        index[key] = (*index.get(key, ()), sha)
    return index


def _key(repo: Path, ref: str) -> str | None:
    """A cited commit's tree and author line, or None when no one commit answers to it."""
    found = git("log", "-1", KEY, "--date=raw", "--end-of-options", f"{ref}^{{commit}}", cwd=repo)
    line = found.stdout.strip()
    return line.split(" ", 1)[1] if found.returncode == 0 and line else None


def commit_map(repo: Path, refs: tuple[str, ...], new: str) -> CommitMap:
    """Pair each citation with the one rewritten commit sharing its tree and author line."""
    index = _index(repo, new)
    pairs: list[Pair] = []
    unmatched: list[str] = []
    ambiguous: list[str] = []
    for ref in refs:
        key = _key(repo, ref)
        found = index.get(key, ()) if key else ()
        if len(found) == 1:
            pairs.append(Pair(cited=ref, rewrite=found[0]))
        elif found:
            ambiguous.append(ref)
        else:
            unmatched.append(ref)
    return CommitMap(pairs=tuple(pairs), unmatched=tuple(unmatched), ambiguous=tuple(ambiguous))


def verdict(found: CommitMap) -> tuple[Decision, str]:
    """runs.history_remap's decision on a commit map, and its reasons in words."""
    judged = evaluate(found, SUBJECT, POLICY, ENTRYPOINT)
    return decide(judged), reasons(judged)


def rewritten(text: str, found: CommitMap) -> str:
    """The trace with each paired citation moved to its rewrite, at the citation's length."""
    moved = {pair.cited: pair.rewrite[: len(pair.cited)] for pair in found.pairs}

    def swap(match: re.Match[str]) -> str:
        return f'{match[1]}"{moved.get(match[2], match[2])}"'

    return CITATION.sub(swap, text)


def main(argv: Sequence[str] | None = None) -> int:
    """history:remap [--repo PATH] [--trace PATH] [--new REV] [--yes] -- a dry run unless --yes."""
    parser = argparse.ArgumentParser(prog=SOURCE)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--trace", type=Path, default=TRACE)
    parser.add_argument("--new", default="HEAD")
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)
    text = args.trace.read_text(encoding="utf-8")
    found = commit_map(args.repo, cited(text), args.new)
    decision, said = verdict(found)
    data = found.model_dump(mode="json")
    if decision.action != "proceed":
        code = refusal_code(decision, "remap_refused")
        return enforce(announce(SOURCE, decision, code, said, data))
    moved = sum(1 for pair in found.pairs if not pair.rewrite.startswith(pair.cited))
    if not args.yes:
        message = f"would move {moved} citation(s); --yes writes them"
        return enforce(announce(SOURCE, decision, "remap_planned", message, data))
    args.trace.write_text(rewritten(text, found), encoding="utf-8")
    message = f"moved {moved} citation(s) in {args.trace.name}"
    return enforce(announce(SOURCE, decision, "remap_written", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
