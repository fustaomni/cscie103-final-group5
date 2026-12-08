# scripts/template_release.py
"""release:template -- develop promoted to main as a release does, and tagged (D.383).

Siblings adopt the template at a pinned commit (D.321), and main is what releases promote. By
the rule release.py records, main moves only as part of a release, never beside one, so the hub
releases itself as a template: the same promotion, then an annotated template-vN tag on the
promoted main. That tag is the commit every adoption pins to. Python observes;
policies/runs/template/release decides, once before main moves and once after.

EVERY REFUSAL COMES FIRST: a tag outside the series, a tag that exists, a dirty tree, an origin
that cannot be fetched, a develop that lacks main. Only then is develop promoted, through
release.py's own promotion: the pull request, the queue, the read-back.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from release import promote_develop_to_main
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
ENTRYPOINT = "data.runs.template.release.deny"
COMMAND = "release:template"
SUBJECT = "template_release"
POLICY = ROOT / "policies" / "runs" / "template" / "release"
USAGE = "usage: mise run run release:template <tag>   e.g. template-v1"

Promoter = Callable[[Path], None]


class ReleaseRequest(Contract):
    """template-release/v1: the repository as observed, before and after promotion."""

    CONTRACT_ID: ClassVar[str] = "template-release/v1"

    contract: Literal["template-release/v1"] = "template-release/v1"
    tag: str
    fetched: bool
    clean: bool
    tag_exists: bool
    develop_contains_main: bool
    attempted: bool
    promoted: bool


def promote_through_release(root: Path) -> None:
    """release.py's own promotion (D.7): its refusals become data rather than an exit."""
    try:
        promote_develop_to_main()
    except SystemExit as stopped:
        raise ValueError(str(stopped) or "promotion stopped") from stopped


def observe(root: Path, tag: str) -> ReleaseRequest:
    """Origin fetched, then the tree, the tag and the two branches as they stand."""
    fetched = git("fetch", "--quiet", "origin", "--prune", "--tags", cwd=root)
    status = git("status", "--porcelain", cwd=root)
    exists = git("rev-parse", "--verify", "--quiet", f"refs/tags/{tag}", cwd=root)
    ancestry = git("merge-base", "--is-ancestor", "origin/main", "origin/develop", cwd=root)
    return ReleaseRequest(
        tag=tag,
        fetched=fetched.returncode == 0,
        clean=status.returncode == 0 and status.stdout.strip() == "",
        tag_exists=exists.returncode == 0,
        develop_contains_main=ancestry.returncode == 0,
        attempted=False,
        promoted=False,
    )


def _promoted(root: Path) -> bool:
    """Whether origin/main, fetched again, now contains origin/develop."""
    fetched = git("fetch", "--quiet", "origin", "--prune", cwd=root)
    held = git("merge-base", "--is-ancestor", "origin/develop", "origin/main", cwd=root)
    return fetched.returncode == 0 and held.returncode == 0


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = ROOT,
    promote: Promoter = promote_through_release,
) -> int:
    """release:template <tag> -- promote and tag, or refuse with every reason first."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    tag = args[0]
    made = observe(root, tag)
    found = evaluate(made, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "template_release_refused")
        observed = made.model_dump(mode="json")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    try:
        promote(root)
    except (OSError, ValueError) as problem:
        reason = str(problem) or type(problem).__name__
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        observed = made.model_dump(mode="json")
        return enforce(announce(COMMAND, stopped, "promotion_failed", reason, observed))
    after = ReleaseRequest(
        tag=made.tag,
        fetched=made.fetched,
        clean=made.clean,
        tag_exists=made.tag_exists,
        develop_contains_main=made.develop_contains_main,
        attempted=True,
        promoted=_promoted(root),
    )
    observed = after.model_dump(mode="json")
    found = evaluate(after, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "template_release_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    commit = git("rev-parse", "origin/main", cwd=root).stdout.strip()
    message = f"Template release {tag}\n\nCommit: {commit}"
    tagged = git("tag", "-a", tag, "origin/main", "-m", message, cwd=root)
    pushed = git("push", "--quiet", "origin", f"refs/tags/{tag}", cwd=root)
    if tagged.returncode != 0 or pushed.returncode != 0:
        reason = (tagged.stderr or pushed.stderr).strip() or f"tagging {tag} failed"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "tag_failed", reason, observed))
    message = f"{tag} tags the promoted main at {commit[:12]}"
    return enforce(announce(COMMAND, decision, "template_released", message, observed))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
