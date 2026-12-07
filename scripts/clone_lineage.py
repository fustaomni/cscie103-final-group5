# scripts/clone_lineage.py
"""Refuse a checkout cut before the history rewrite (D.635).

WHY: a clone made before the rewrite still holds the old history, and its next push or pull
request would publish it again. contracts/lineage.toml names the epoch, a commit of the rewritten
history; a checkout whose HEAD does not descend from it was cut before the rewrite.

OBSERVED, NEVER CONCLUDED: git merge-base --is-ancestor answers held or not_held; any other
answer, such as an epoch this checkout never fetched, is unknown. runs.clone_lineage decides.
"""

from __future__ import annotations

import argparse
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "clone_lineage"
POLICY = ROOT / "policies" / "runs" / "clone_lineage"
ENTRYPOINT = "data.runs.clone_lineage.deny"
LINEAGE = ROOT / "contracts" / "lineage.toml"

Held = Literal["held", "not_held", "unknown"]
ANSWERS: dict[int, Held] = {0: "held", 1: "not_held"}


class Lineage(Contract):
    """clone-lineage/v1: the epoch every checkout of the rewritten history descends from."""

    contract: Literal["clone-lineage/v1"] = "clone-lineage/v1"
    epoch: str


class CheckoutLineage(Contract):
    """checkout-lineage/v1: whether a checkout's HEAD descends from the declared epoch."""

    contract: Literal["checkout-lineage/v1"] = "checkout-lineage/v1"
    repo: str
    epoch: str
    head: Held


def observe(repo: Path, lineage: Path) -> CheckoutLineage:
    """The declared epoch, and whether the checkout's HEAD descends from it."""
    declared = Lineage.model_validate(tomllib.loads(lineage.read_text(encoding="utf-8")))
    found = git("merge-base", "--is-ancestor", "--end-of-options", declared.epoch, "HEAD", cwd=repo)
    head: Held = ANSWERS.get(found.returncode, "unknown")
    return CheckoutLineage(repo=str(repo), epoch=declared.epoch, head=head)


def main(argv: Sequence[str] | None = None) -> int:
    """Refuse a checkout whose HEAD does not descend from the declared lineage epoch."""
    parser = argparse.ArgumentParser(prog="hook:lineage")
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--lineage", type=Path, default=LINEAGE)
    args = parser.parse_args(argv)
    checked = observe(args.repo, args.lineage)
    found = evaluate(checked, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    held = decision.action == "proceed"
    code = "lineage_held" if held else refusal_code(decision, "lineage_refused")
    message = reasons(found) or f"HEAD descends from lineage epoch {checked.epoch}"
    data = checked.model_dump(mode="json")
    return enforce(announce("hook:lineage", decision, code, message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
