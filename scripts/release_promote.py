# scripts/release_promote.py
"""release:promote -- develop promoted to main as a release does, and tagged vN (D.521).

A generated project deploys production from main (D.523), and main moves only as part of a
release. release:template tags a template version, template-vN, which a project is not; this
keeps release:template's observation, promotion and read-back, and tags the promoted main vN.
Python observes; policies/runs/release/promote decides, once before main moves and once after.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from spine import decide, enforce, evaluate, halted, reasons, refusal_code
from template_release import Promoter, ReleaseRequest, observe, promote_through_release

ROOT = Path(__file__).resolve().parent.parent
ENTRYPOINT = "data.runs.release.promote.deny"
COMMAND = "release:promote"
SUBJECT = "release_promote"
POLICY = ROOT / "policies" / "runs" / "release" / "promote"
USAGE = "usage: mise run run release:promote <tag>   e.g. v1"
# A RELEASE TAG MADE HERE BUT NEVER PUSHED IS FINISHED, NOT REFUSED (F.225): v14 and v15 were
# tagged on the promoted main while their push failed, so origin lacks the tag a rollback reads.
PUSH_SUBJECT = "release_tag_push"
PUSH_POLICY = ROOT / "policies" / "runs" / "release" / "tag_push"
PUSH_ENTRYPOINT = "data.runs.release.tag_push.deny"
NO_ERROR_TEXT = "git gave no error text"


class TagPush(Contract):
    """A release tag this clone holds, judged before it is pushed to origin (F.225)."""

    tag: str
    local: bool
    on_origin: bool
    on_main: bool


def _tag_push(root: Path, tag: str) -> TagPush:
    """Whether the tag is here, on origin, and on origin/main's history."""
    ref = f"refs/tags/{tag}"
    local = git("rev-parse", "--verify", "--quiet", ref, cwd=root)
    remote = git("ls-remote", "--exit-code", "--tags", "origin", ref, cwd=root)
    held = git("merge-base", "--is-ancestor", f"{ref}^{{commit}}", "origin/main", cwd=root)
    return TagPush(
        tag=tag,
        local=local.returncode == 0,
        on_origin=remote.returncode == 0,
        on_main=held.returncode == 0,
    )


def _push_error(root: Path, tag: str) -> str | None:
    """The push's own error, never the tag's hook output; None once origin holds the tag."""
    pushed = git("push", "--quiet", "origin", f"refs/tags/{tag}", cwd=root)
    if pushed.returncode == 0:
        return None
    return f"git push of {tag} failed: {pushed.stderr.strip() or NO_ERROR_TEXT}"


def _push_held(root: Path, held: TagPush) -> int:
    """F.225: a release tag main holds and origin lacks is pushed, with no second promotion."""
    observed = held.model_dump(mode="json")
    found = evaluate(held, PUSH_SUBJECT, PUSH_POLICY, PUSH_ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "tag_push_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    failed = _push_error(root, held.tag)
    if failed is not None:
        stopped = halted(PUSH_SUBJECT, PUSH_ENTRYPOINT, PUSH_POLICY, failed)
        return enforce(announce(COMMAND, stopped, "tag_push_failed", failed, observed))
    message = f"{held.tag} was held only here; origin now holds it"
    return enforce(announce(COMMAND, decision, "release_tag_pushed", message, observed))


def _landed(root: Path) -> bool:
    """Whether origin/main, fetched again, now contains origin/develop."""
    fetched = git("fetch", "--quiet", "origin", "--prune", cwd=root)
    held = git("merge-base", "--is-ancestor", "origin/develop", "origin/main", cwd=root)
    return fetched.returncode == 0 and held.returncode == 0


def _observed(root: Path, tag: str) -> ReleaseRequest:
    """release:template's observation of this promotion, its contract named here (D.521)."""
    return observe(root, tag)


def _attempted(made: ReleaseRequest, root: Path) -> ReleaseRequest:
    """The same request once the promotion was attempted, with whether it landed."""
    return made.model_copy(update={"attempted": True, "promoted": _landed(root)})


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = ROOT,
    promote: Promoter = promote_through_release,
) -> int:
    """release:promote <tag> -- promote and tag vN, or refuse with every reason first."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    made = _observed(root, args[0])
    if made.tag_exists:
        pending = _tag_push(root, made.tag)
        if not pending.on_origin:
            return _push_held(root, pending)
    observed = made.model_dump(mode="json")
    found = evaluate(made, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "release_promote_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    try:
        promote(root)
    except (OSError, ValueError) as problem:
        reason = str(problem) or type(problem).__name__
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "promotion_failed", reason, observed))
    after = _attempted(made, root)
    observed = after.model_dump(mode="json")
    found = evaluate(after, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "release_promote_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    commit = git("rev-parse", "origin/main", cwd=root).stdout.strip()
    note = f"Release {made.tag}\n\nCommit: {commit}"
    tagged = git("tag", "-a", made.tag, "origin/main", "-m", note, cwd=root)
    if tagged.returncode != 0:
        reason = f"git tag {made.tag} failed: {tagged.stderr.strip() or NO_ERROR_TEXT}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "tag_failed", reason, observed))
    failed = _push_error(root, made.tag)
    if failed is not None:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, failed)
        return enforce(announce(COMMAND, stopped, "tag_push_failed", failed, observed))
    message = f"{made.tag} tags the promoted main at {commit[:12]}"
    return enforce(announce(COMMAND, decision, "release_promoted", message, observed))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
