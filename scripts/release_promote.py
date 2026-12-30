# scripts/release_promote.py
"""release:promote -- develop promoted to main as a release does, and tagged vN (D.521).

A generated project deploys production from main (D.523), and main moves only as part of a
release. release:template tags a template version, template-vN, which a project is not; this
keeps release:template's observation, promotion and read-back, and tags the promoted main vN.
Python observes; policies/runs/release/promote decides, once before main moves and once after.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from bounded import Exited, run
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
# A PROMOTION THAT LANDED BUT WAS NEVER TAGGED IS FINISHED, NOT REFUSED (F.275): v33's promotion
# merged while its reads failed, so its re-run found develop behind main and was refused.
LANDED_SUBJECT = "release_landed"
LANDED_ENTRYPOINT = "data.runs.release.promote.resume_deny"
# A RELEASE WHOSE BACK-MERGE NEVER LANDED IS MERGED BACK, NOT REFUSED (F.283): v35 was tagged and
# pushed while develop never came to hold main, so v36 was refused until a hand-run back-merge.
BACK_MERGE_ENTRYPOINT = "data.runs.release.promote.back_merge_deny"
NO_ERROR_TEXT = "git gave no error text"
# F.229: every back-merge after a release is recorded as this step, as the hand-run ones were.
BACK_MERGE_STEP = "F.229"
BACK_MERGE_DEADLINE = 300.0

BackMerge = Callable[[Path, str], str | None]


class TagPush(Contract):
    """A release tag this clone holds, judged before it is pushed to origin (F.225)."""

    tag: str
    local: bool
    on_origin: bool
    on_main: bool


class Landed(Contract):
    """A promotion origin/main holds while no release tag names it, judged before it is tagged."""

    tag: str
    fetched: bool
    clean: bool
    tag_exists: bool
    develop_contains_main: bool
    main_tagged: bool
    main_tag: str
    main_tag_released: bool
    promotion: bool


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
    """The push's error and its hooks' own words; None once origin holds the tag (F.268).

    git hands a pre-push hook's stdout back as the push's stdout, not its stderr, so a refusal a
    hook announced there was lost while only git's one-line error was kept.
    """
    pushed = git("push", "--quiet", "origin", f"refs/tags/{tag}", cwd=root)
    if pushed.returncode == 0:
        return None
    said = "\n".join(part for part in (pushed.stderr.strip(), pushed.stdout.strip()) if part)
    return f"git push of {tag} failed: {said or NO_ERROR_TEXT}"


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


def _landed(root: Path, promoted: str) -> bool:
    """Whether origin/main, fetched again, now contains the develop commit that was promoted.

    F.263: develop may move while the queue runs, so main is judged against the commit the
    promotion carried, never against develop as it stands afterwards.
    """
    fetched = git("fetch", "--quiet", "origin", "--prune", cwd=root)
    held = git("merge-base", "--is-ancestor", "--end-of-options", promoted, "origin/main", cwd=root)
    return fetched.returncode == 0 and held.returncode == 0


def _landed_release(root: Path, made: ReleaseRequest) -> Landed:
    """F.275: whether origin/main's tip merges develop's history while no release tag names it.

    main moves only as a release does (D.523), so a tip whose second parent develop holds is a
    promotion, and one that no vN tag points at is a promotion whose run stopped before its tag.
    """
    tags = git("tag", "--list", "v*", "--points-at", "origin/main", cwd=root)
    merged = git("merge-base", "--is-ancestor", "origin/main^2", "origin/develop", cwd=root)
    # F.283: the tag on main counts as a release only once origin holds it too.
    named = (tags.stdout.split() or [""])[0] if tags.returncode == 0 else ""
    published = git("ls-remote", "--exit-code", "--tags", "origin", f"refs/tags/{named}", cwd=root)
    return Landed(
        tag=made.tag,
        fetched=made.fetched,
        clean=made.clean,
        tag_exists=made.tag_exists,
        develop_contains_main=made.develop_contains_main,
        main_tagged=tags.returncode != 0 or bool(tags.stdout.strip()),
        main_tag=named,
        main_tag_released=bool(named) and published.returncode == 0,
        promotion=merged.returncode == 0,
    )


def _resume_landed(root: Path, made: ReleaseRequest, back_merge: BackMerge) -> int | None:
    """F.275: tag a promotion origin/main already holds; None when the policy admits no resume.

    No resume is no refusal of the release: the ordinary path then judges it, as before F.275.
    """
    landed = _landed_release(root, made)
    resumed = landed.model_dump(mode="json")
    verdict = decide(evaluate(landed, LANDED_SUBJECT, POLICY, LANDED_ENTRYPOINT))
    if verdict.action != "proceed":
        return None
    head = git("rev-parse", "origin/main", cwd=root).stdout.strip()
    note = f"Release {landed.tag}\n\nCommit: {head}"
    marked = git("tag", "-a", landed.tag, head, "-m", note, cwd=root)
    if marked.returncode != 0:
        failure = f"git tag {landed.tag} failed: {marked.stderr.strip() or NO_ERROR_TEXT}"
        stopped = halted(LANDED_SUBJECT, LANDED_ENTRYPOINT, POLICY, failure)
        return enforce(announce(COMMAND, stopped, "tag_failed", failure, resumed))
    unpushed = _push_error(root, landed.tag)
    if unpushed is not None:
        stopped = halted(LANDED_SUBJECT, LANDED_ENTRYPOINT, POLICY, unpushed)
        return enforce(announce(COMMAND, stopped, "tag_push_failed", unpushed, resumed))
    # F.229 holds for a resumed release too: develop holds main again before it is reported.
    kept = back_merge(root, landed.tag)
    if kept is not None:
        failure = f"{landed.tag} is released and pushed, but main was not merged back: {kept}"
        stopped = halted(LANDED_SUBJECT, LANDED_ENTRYPOINT, POLICY, failure)
        return enforce(announce(COMMAND, stopped, "back_merge_failed", failure, resumed))
    message = f"{landed.tag} tags the promotion origin/main already held, at {head[:12]}"
    return enforce(announce(COMMAND, verdict, "release_resumed", message, resumed))


def _finish_back_merge(root: Path, made: ReleaseRequest, back_merge: BackMerge) -> int | None:
    """F.283: merge back a tagged release whose back-merge never landed; None when not admitted.

    No admission is no refusal of the release: the ordinary path then judges it, as before F.283.
    """
    behind = _landed_release(root, made)
    seen = behind.model_dump(mode="json")
    admitted = decide(evaluate(behind, LANDED_SUBJECT, POLICY, BACK_MERGE_ENTRYPOINT))
    if admitted.action != "proceed":
        return None
    unmerged_back = back_merge(root, behind.main_tag)
    if unmerged_back is not None:
        failure = f"{behind.main_tag} is released, but main was not merged back: {unmerged_back}"
        stopped = halted(LANDED_SUBJECT, BACK_MERGE_ENTRYPOINT, POLICY, failure)
        return enforce(announce(COMMAND, stopped, "back_merge_failed", failure, seen))
    message = (
        f"{behind.main_tag} is merged back into develop; once it merges, release:promote "
        f"{behind.tag} promotes develop"
    )
    return enforce(announce(COMMAND, admitted, "release_back_merged", message, seen))


def _observed(root: Path, tag: str) -> ReleaseRequest:
    """release:template's observation of this promotion, its contract named here (D.521)."""
    return observe(root, tag)


def _attempted(made: ReleaseRequest, root: Path, promoted: str) -> ReleaseRequest:
    """The same request once the promotion was attempted, with whether it landed."""
    return made.model_copy(update={"attempted": True, "promoted": _landed(root, promoted)})


def _git_step(root: Path, *args: str) -> tuple[str | None, str]:
    """(None, stdout) once git exits 0, called through gitenv as every git call is."""
    done = git(*args, cwd=root)
    if done.returncode == 0:
        return None, done.stdout.strip()
    said = done.stderr.strip() or done.stdout.strip() or NO_ERROR_TEXT
    return f"git {args[0]} failed: {said}", ""


def _gh_step(root: Path, *args: str) -> str | None:
    """None once gh exits 0 within its deadline; otherwise its own words, or how it ended."""
    result = run(["gh", *args], deadline=BACK_MERGE_DEADLINE, cwd=root)
    ended = result.termination
    if isinstance(ended, Exited) and ended.code == 0:
        return None
    said = (result.stderr or result.stdout or "").strip() or str(ended)
    return f"gh {' '.join(args[:2])} failed: {said}"


def back_merge_through_queue(root: Path, tag: str) -> str | None:
    """F.229: origin/main merged onto origin/develop as a new branch, then queued into develop.

    develop is protected, so the back-merge travels as every change does: a pull request the
    merge queue merges (gh pr merge needs no strategy on a queued branch). The merge commit is
    built without a working tree, by git merge-tree --write-tree and then commit-tree with both
    parents, so no checkout is made anywhere and this clone's branch never moves.
    None once it is queued; otherwise the first failing step's own words.
    """
    branch = f"feature/back-merge-{tag}"
    message = (
        f"chore(release): back-merge main into develop after {tag}\n\n"
        "main carries the release merge commit develop never received. Merging it back makes\n"
        "main an ancestor of develop, so the next promotion is current with its base.\n\n"
        f"Plan-Step: {BACK_MERGE_STEP}"
    )
    failed, _ = _git_step(root, "fetch", "origin", "--prune")
    if failed is not None:
        return failed
    merged = ("merge-tree", "--write-tree", "origin/develop", "origin/main")
    failed, written = _git_step(root, *merged)
    if failed is not None:
        return failed
    tree = written.split()[0] if written else ""
    parents = ("-p", "origin/develop", "-p", "origin/main")
    failed, commit = _git_step(root, "commit-tree", tree, *parents, "-m", message)
    if failed is not None:
        return failed
    failed, _ = _git_step(root, "push", "origin", f"{commit}:refs/heads/{branch}")
    if failed is not None:
        return failed
    requests = (
        (
            "pr",
            "create",
            "--base",
            "develop",
            "--head",
            branch,
            # F.259: gh is given the title and body, so it never computes defaults from a
            # base...head range the checkout may not hold, as after v27 and v28.
            "--title",
            f"chore(release): back-merge main into develop after {tag}",
            "--body",
            f"Merges main into develop after {tag}, so develop holds main (F.229, F.259).",
        ),
        ("pr", "merge", branch),
    )
    for request in requests:
        failed = _gh_step(root, *request)
        if failed is not None:
            return failed
    return None


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = ROOT,
    promote: Promoter = promote_through_release,
    back_merge: BackMerge = back_merge_through_queue,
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
    # F.275: a promotion origin/main already holds, untagged, is tagged now rather than refused.
    resumed = _resume_landed(root, made, back_merge)
    if resumed is not None:
        return resumed
    # F.283: a tagged release whose back-merge never landed is merged back, never refused.
    finished = _finish_back_merge(root, made, back_merge)
    if finished is not None:
        return finished
    observed = made.model_dump(mode="json")
    found = evaluate(made, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "release_promote_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    # F.263: the develop commit this promotion carries, read before develop can move again.
    promoted = git("rev-parse", "origin/develop", cwd=root).stdout.strip()
    try:
        promote(root)
    except (OSError, ValueError) as problem:
        reason = str(problem) or type(problem).__name__
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "promotion_failed", reason, observed))
    after = _attempted(made, root, promoted)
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
    # F.229: DEVELOP HOLDS MAIN AGAIN, so the next release:promote is never refused as behind.
    unmerged = back_merge(root, made.tag)
    if unmerged is not None:
        reason = f"{made.tag} is released and pushed, but main was not merged back: {unmerged}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "back_merge_failed", reason, observed))
    message = f"{made.tag} tags the promoted main at {commit[:12]}"
    return enforce(announce(COMMAND, decision, "release_promoted", message, observed))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
