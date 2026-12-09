# scripts/tags_list.py
"""tags:list -- every tag, here and on origin, as data (D.346).

Ported from cs1090a-data-science's tags:list (PI.117): a stray tag was made in a checkout and
nothing could list it, so it could not be seen on both sides at once.

--refs, AS 2026 PRACTICE ADVISES: without it ls-remote lists an annotated tag twice, itself and
its peeled ^{}. AN ORIGIN THAT CANNOT BE READ IS REFUSED, never reported as an origin holding no
tags: the evidence records whether each side was read, and runs.tags_list judges it, because
tags:remove (D.347) must never act on a remote it failed to read. Every git call goes through
gitenv, in its scrubbed environment.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "tags_list"
POLICY = ROOT / "policies" / "runs" / "tags_list"
ENTRYPOINT = "data.runs.tags_list.deny"
PREFIX = "refs/tags/"


class TagsEvidence(Contract):
    """tags-evidence/v1: whether each side's tags were read, and git's word if not."""

    contract: Literal["tags-evidence/v1"] = "tags-evidence/v1"
    local_listed: bool
    origin_listed: bool
    error: str | None = None


class TagListing(Contract):
    local: tuple[str, ...]
    origin: tuple[str, ...]


class TagsResult(Contract):
    outcome: Literal["listed", "refused"]
    message: str
    evidence: TagsEvidence
    listing: TagListing
    decision: Decision


def _first_line(stderr: str, command: str, code: int) -> str:
    return (stderr.strip().splitlines() or [f"git {command} exited {code}"])[0]


def observe(root: Path) -> tuple[TagsEvidence, TagListing]:
    """Both listings, and whether each was read; a side not read is empty and says so."""
    here = git("tag", "--list", cwd=root)
    if here.returncode != 0:
        error = _first_line(here.stderr, "tag", here.returncode)
        evidence = TagsEvidence(local_listed=False, origin_listed=False, error=error)
        return evidence, TagListing(local=(), origin=())
    local = tuple(sorted(name.strip() for name in here.stdout.splitlines() if name.strip()))
    there = git("ls-remote", "--tags", "--refs", "origin", cwd=root)
    if there.returncode != 0:
        error = _first_line(there.stderr, "ls-remote", there.returncode)
        evidence = TagsEvidence(local_listed=True, origin_listed=False, error=error)
        return evidence, TagListing(local=local, origin=())
    names: list[str] = []
    for line in there.stdout.splitlines():
        ref = line.partition("\t")[2]
        if ref.startswith(PREFIX):
            names.append(ref.removeprefix(PREFIX))
    listing = TagListing(local=local, origin=tuple(sorted(names)))
    return TagsEvidence(local_listed=True, origin_listed=True), listing


def list_tags(root: Path) -> TagsResult:
    """Both sides read, judged, and reported only when the judgement allows it."""
    evidence, listing = observe(root)
    found = evaluate(evidence, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        return TagsResult(
            outcome="refused",
            message=reasons(found),
            evidence=evidence,
            listing=listing,
            decision=decision,
        )
    message = f"{len(listing.local)} tag(s) here, {len(listing.origin)} on origin"
    return TagsResult(
        outcome="listed", message=message, evidence=evidence, listing=listing, decision=decision
    )


def main(argv: Sequence[str] | None = None) -> int:
    """tags:list: this repository's tags and origin's, as data."""
    del argv
    result = list_tags(ROOT)
    code = (
        refusal_code(result.decision, "tags_refused")
        if result.outcome == "refused"
        else "tags_listed"
    )
    data = result.model_dump(mode="json")
    return enforce(announce("tags:list", result.decision, code, result.message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
