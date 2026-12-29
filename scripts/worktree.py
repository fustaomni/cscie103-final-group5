"""Manage linked worktrees: add, list, remove.

WHY A SCRIPT AND NOT `git worktree add` TYPED BY HAND
Every project operation is a mise task. A hand-typed worktree leaves no record
of where worktrees go, what they are named, or what setup they need -- and the
setup is what bites, because git copies none of it.

WHAT GIT DOES NOT COPY, AND WHY add RUNS setup
A fresh worktree has no .venv, an untrusted mise.toml, and no installed git
hooks, so `mise run check` cannot run in it and neither can a commit. The
guidance is to "script the setup that git doesn't copy"; here that is
`mise run setup`, which already owns exactly those three things.

LAYOUT: SIBLING DIRECTORIES, NAMED AFTER THE BRANCH
The dominant convention, because it avoids nested .git problems and makes active
work visible from one `ls`. Branch slashes do not translate to folder names, so
feature/workstation-as-code becomes <repo>-workstation-as-code.

REMOVAL IS DELIBERATELY UNFORGIVING
`git worktree remove` refuses on modified or untracked files, and --force is "a
good way to lose a .env you copied in" -- so --force is never passed. A branch is
deleted only once origin/develop contains its tip (D.229): `git branch -d` judges a
branch that has an upstream against that upstream, so for a pushed branch it proves a
push, never a merge. Neither check is a limitation to route around; both are the check.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pydantic import ValidationError

import machine_trust
import worktree_adopt
import worktree_request
from bounded import Exited
from command_outcome import CommandOutcome
from gitenv import git as git_run
from gitenv import scrubbed_env
from nix_remediation import ActionableError
from plan_files import branch_steps, merge_message
from pr import _push_env
from safe_exec import ExecRequest
from safe_exec import run as run_bounded
from setup_env import setup_environment
from worktree_fill import add_filled, unprovisioned

# TWO PARENTS, NOT THREE. This file moved from scripts/git/worktree.py to
# scripts/worktree.py, and the depth moved with it. Three levels reached
# ~/ltphongssvn -- not a git repository -- and every command failed with
# "fatal: not a git repository". A path computed by counting is a path that
# breaks when a file moves.
ROOT = Path(__file__).resolve().parent.parent
# THE MERGE TARGET A BRANCH MUST BE CONTAINED IN BEFORE IT IS DELETED (D.229).
DEVELOP = "refs/remotes/origin/develop"
# HOW LONG plan:add MAY RUN IN A NEW WORKTREE (F.279, D.727): it reads and writes the plan files.
PLAN_ADD_DEADLINE = 300.0


def _git(*args: str, cwd: Path | None = None) -> str:
    # SCRUBBED ENVIRONMENT, NOT bare subprocess.run. GIT_DIR and friends are
    # exported into every hook and OVERRIDE cwd, so a git call made from a hook
    # operates on the hook's repository no matter where it was pointed. This is
    # worktree plumbing; being silently redirected to a different worktree is
    # precisely the failure it must not have.
    result = git_run(*args, cwd=cwd or ROOT)
    if result.returncode != 0:
        print(result.stderr.strip(), file=sys.stderr)
        raise SystemExit(f"git {' '.join(args)} failed")
    return result.stdout


def parse_worktrees() -> list[dict[str, str]]:
    """Parse `git worktree list --porcelain -z`, failing closed.

    -z IS NOT OPTIONAL. `worktree list --porcelain` does NOT quote paths, so a
    path containing a newline silently corrupts a line-based parser -- and the
    git docs recommend combining --porcelain with -z for exactly this reason.

    FAIL CLOSED: an unrecognised record shape refuses the whole inventory rather
    than returning a partial one. Destructive verbs sit on this parser, and
    acting on a half-understood list is how the wrong directory gets removed.
    """
    raw = subprocess.run(
        ["git", "worktree", "list", "--porcelain", "-z"],
        capture_output=True,
        check=False,
        cwd=ROOT,
        env=scrubbed_env(),
    )
    if raw.returncode != 0:
        print(raw.stderr.decode(errors="replace").strip(), file=sys.stderr)
        raise SystemExit("git worktree list failed")

    worktrees: list[dict[str, str]] = []
    current: dict[str, str] = {}

    for token in raw.stdout.split(b"\0"):
        if token == b"":
            # An empty token closes a record.
            if current:
                worktrees.append(current)
                current = {}
            continue

        try:
            text = token.decode("utf-8")
        except UnicodeDecodeError as error:
            raise SystemExit(f"worktree path is not UTF-8: {error}") from error

        key, _, value = text.partition(" ")
        if key not in {"worktree", "HEAD", "branch", "bare", "detached", "locked", "prunable"}:
            raise SystemExit(f"unrecognised worktree attribute {key!r}; refusing to continue")
        current[key] = value

    if current:
        worktrees.append(current)

    if not worktrees or "worktree" not in worktrees[0]:
        raise SystemExit("no main worktree reported; is this a git repository?")
    if "bare" in worktrees[0]:
        raise SystemExit(
            "the main worktree is bare. The sibling layout composes paths from a "
            "parent checkout, and a bare repository has none."
        )

    return worktrees


def sibling_path(slug: str) -> Path:
    main = Path(parse_worktrees()[0]["worktree"])
    return main.parent / f"{main.name}-{slug}"


def claim(path: Path, branch: str) -> None:
    """The new branch published to origin at once (D.425), over a kept-alive ssh (D.534).

    A REFUSED PUSH SAYS WHY (D.534): git's exit and its own stderr, never only that it failed.
    """
    refspec = f"{branch}:refs/heads/{branch}"
    pushed = git_run("push", "--quiet", "origin", refspec, cwd=path, extra_env=_push_env())
    if pushed.returncode != 0:
        # BOTH STREAMS (D.543): the pre-push hook speaks on git's stdout, git on its stderr.
        from worktree_claim import explained, observe

        refusal = observe(branch, pushed.returncode, pushed.stdout, pushed.stderr)
        raise SystemExit(
            f"{branch} could not be claimed on origin: git push exited {pushed.returncode}: "
            f"{pushed.stderr.strip()}; remove {path}, then retry"
            f"{explained(refusal)}"
        )


def cut(root: Path, path: Path, branch: str, base: str | None) -> str:
    """Cut `branch` at `path` from origin/develop, or from a published feature branch (D.304).

    A STACKED BASE IS PUBLISHED FEATURE WORK: a fix to unmerged work is built on that work, and
    nowhere else can it be. develop is the default and is never named; main is never a base.
    The base must be on origin after the fetch: a branch cut from a commit nobody else has would
    carry work no pull request can show.
    """
    if base is not None and not base.startswith("feature/"):
        raise SystemExit(f"refusing base {base!r}: only a feature branch on origin is a base")
    _git("fetch", "origin", "--prune", "--quiet", cwd=root)
    ref = "origin/develop" if base is None else f"origin/{base}"
    # ONLY A NAMED BASE IS VERIFIED (D.304): develop's cut, which D.425 proves, never was.
    if base is not None:
        found = git_run("rev-parse", "--verify", "--quiet", f"refs/remotes/{ref}", cwd=root)
        if found.returncode != 0:
            raise SystemExit(f"refusing base {base!r}: {ref} does not exist on origin")
    # FILLED, NEVER CHECKED OUT (D.500): a checkout's reset moves a ref in the new tree, whose
    # reference-transaction hook needs the environment that setup gives it.
    failure = add_filled(root, path, branch, ref, unprovisioned)
    if failure is not None:
        raise SystemExit(failure)
    return ref


def _local(branch: str) -> bool:
    """Whether this checkout already holds `branch` as a local branch (F.149)."""
    found = git_run("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=ROOT)
    return found.returncode == 0


def adopt(root: Path, path: Path, branch: str, base: str | None) -> str:
    """Check an existing, unpublished local branch out at `path`, never cutting it again (F.149).

    git worktree add <path> <branch> checks out a branch that exists, and refuses one another
    worktree has checked out; -b refuses it outright. cmd_add has already proven origin does not
    hold it (D.425), so no other session owns it, and the claim after setup publishes it. A base is
    refused: the branch already has its history.
    """
    if base is not None:
        raise SystemExit(f"refusing base {base!r}: local {branch} is adopted as it stands")
    failure = add_filled(root, path, None, branch, unprovisioned, adopt=True)
    if failure is not None:
        raise SystemExit(failure)
    return branch


def provision(path: Path) -> tuple[list[str], bool]:
    """Trust every config mise loads in a new checkout, then set it up (D.427, D.634).

    Shared by worktree:add and clone:fresh. Returns the configs left untrusted, in which case
    setup never ran, and whether setup succeeded.
    """
    # THE NEW CHECKOUT MANAGES ITS OWN ENVIRONMENT: uv locates it from the working
    # directory, so the caller's VIRTUAL_ENV is removed, not inherited (D.12).
    env = setup_environment(os.environ)
    # EVERY CONFIG mise LOADS HERE, GATED, THEN TRUSTED BY ITS OWN PATH (D.427). A bare mise
    # trust reached mise.toml alone, so on FAS mise.ood.toml stayed untrusted and setup ran
    # under nix develop, which FAS does not have.
    decisions = (_trust(path), *machine_trust.trust_environments(path))
    untrusted = [decision.config for decision in decisions if not decision.trusted]
    if untrusted:
        return untrusted, False
    if subprocess.run(["mise", "run", "setup"], cwd=path, check=False, env=env).returncode != 0:
        return [], False
    return [], True


class AdoptRefusedError(ActionableError):
    """A branch worktree:adopt will not continue: origin lacks it, or its local copy diverged."""

    code = "ERR_WORKTREE_ADOPT_REFUSED"


def cmd_adopt(slug: str) -> int:
    """Continue a branch origin holds in a new worktree at origin's tip that tracks it (D.564).

    ADOPTED, NEVER CUT: D.425 still refuses worktree:add for a branch origin holds, so an open pull
    request's branch comes back into a fresh clone only through here, at what origin holds.
    """
    # DECIDED BEFORE GIT RUNS, as worktree:add is (D.135): the slug crosses the trust boundary,
    # so the typed request and runs.worktree_request judge it before anything is fetched.
    request = worktree_request.observe(slug)
    decision, said = worktree_request.verdict(request)
    if decision.action != "proceed":
        raise AdoptRefusedError(
            f"refusing {slug!r}: {decision.reason_code}: {said}",
            remediation="name a slug runs.worktree_request allows",
        )
    branch = f"feature/{slug}"
    upstream = f"origin/{branch}"
    path = sibling_path(slug)
    # OBSERVED HERE, DECIDED BY runs.worktree_adopt (D.564): a refusal is a policy decision
    # with its registered code, never a branch on prose.
    listed = git_run("ls-remote", "--heads", "origin", f"refs/heads/{branch}")
    held = bool(listed.stdout.strip())
    diverged = False
    if held:
        _git("fetch", "origin", branch)
        local = git_run("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
        if local.returncode == 0:
            contained = git_run("merge-base", "--is-ancestor", local.stdout.strip(), upstream)
            diverged = contained.returncode != 0
    adoption = worktree_adopt.Adoption(branch=branch, held=held, diverged=diverged)
    decided, said = worktree_adopt.judge(adoption)
    if decided.action != "proceed":
        raise AdoptRefusedError(
            f"refusing {branch}: {said}",
            remediation=f"worktree:add {slug} starts a new branch; push a diverged one first",
        )
    failure = add_filled(ROOT, path, branch, upstream, unprovisioned)
    if failure is not None:
        raise AdoptRefusedError(
            f"{branch} could not be added at {path}: {failure}",
            remediation=f"remove {path} if it is left behind, then adopt again",
        )
    _git("branch", f"--set-upstream-to={upstream}", branch, cwd=path)
    print(f"adopted {branch} at {upstream} in {path}\\n")
    # SETUP IS NOT OPTIONAL, as for worktree:add: without it the worktree cannot gate a commit.
    refused, ready = provision(path)
    if refused or not ready:
        print(f"setup did not complete in {path}; remove it: mise run run worktree:remove {slug}")
        return 1
    print(f"next:\\n  cd {path}")
    return 0


def plan_in(path: Path, spec: Path) -> int:
    """plan:add run inside the new worktree, through its own run gateway (F.279, D.727).

    THROUGH safe_exec (D.146): an absolute mise, the environment setup declares and a deadline,
    so the exec ratchet holds; its output is shown as it was, and anything but exit 0 fails.
    """
    program = shutil.which("mise")
    if program is None:
        print("mise is not on PATH, so plan:add cannot run in the new worktree", file=sys.stderr)
        return 1
    request = ExecRequest(
        program=program,
        arguments=("run", "run", "plan:add", str(spec.resolve())),
        deadline_seconds=PLAN_ADD_DEADLINE,
        environment=dict(setup_environment(os.environ)),
        cwd=str(path),
    )
    done = run_bounded(request)
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    return done.termination.code if isinstance(done.termination, Exited) else 1


def observe_develop(slug: str) -> tuple[str, ...] | None:
    """F.281: fetch origin, then the steps origin/develop's plan builds on slug's branch.

    THE ONE SEAM TO THE REMOTE THAT worktree:add CROSSES: tests/conftest.py answers it for every
    proof but those marked develop_observed, so no unit test fetches or reads a plan through git.
    A failed fetch is refused here; None means origin/develop's plan could not be read.
    """
    fetched = git_run("fetch", "origin", "--prune", "--quiet")
    if fetched.returncode != 0:
        raise SystemExit(f"refusing {slug!r}: git fetch origin failed: {fetched.stderr.strip()}")
    return worktree_request.develop_steps(f"feature/{slug}")


def cmd_add(slug: str, base: str | None = None, plan: Path | None = None) -> int:
    if not slug:
        raise SystemExit("slug must be lowercase kebab-case: ''")
    # JUDGED AGAINST THE DEVELOP ORIGIN HOLDS NOW (F.281): the plan is fetched first and read at
    # origin/develop, so a step develop planned since this clone's last fetch serves the branch;
    # a fetch or a read that fails is refused before anything is judged, never a stale verdict.
    developed = observe_develop(slug)
    if developed is None:
        raise SystemExit(f"refusing {slug!r}: origin/develop's plan could not be read")
    # DECIDED BEFORE ANY CUT (D.135): the typed request names who asked and the planned steps
    # its branch serves; runs.worktree_request refuses it, and a refusal leaves nothing behind.
    # PLANNED WITH THE WORKTREE (F.279, D.727): a --plan spec must plan a step on this branch.
    planned = worktree_request.planned_steps(plan, f"feature/{slug}") if plan is not None else ()
    if plan is not None and not planned:
        raise SystemExit(f"refusing {slug!r}: {plan} plans no step on feature/{slug}")
    request = worktree_request.observe(slug, planned=planned, develop=developed)
    decision, said = worktree_request.verdict(request)
    if decision.action != "proceed":
        raise SystemExit(f"refusing {slug!r}: {decision.reason_code}: {said}")

    branch = f"feature/{slug}"
    path = sibling_path(slug)

    if path.exists():
        raise SystemExit(f"{path} already exists. Remove it first: mise run worktree:remove {slug}")

    # ONE SESSION PER BRANCH (D.425): a branch origin already holds is never cut again.
    held = git_run("ls-remote", "--heads", "origin", f"refs/heads/{branch}")
    if held.stdout.strip():
        raise SystemExit(f"{branch}: origin already holds it, so another session owns it")
    ref = adopt(ROOT, path, branch, base) if _local(branch) else cut(ROOT, path, branch, base)
    print(f"created {path} on {branch}, from {ref}\n")

    # SETUP IS NOT OPTIONAL. Without it the worktree has no .venv, an untrusted
    # mise.toml and no hooks, so the gate cannot run and a commit is refused.
    print("running setup in the new worktree...")
    refused, ready = provision(path)
    if refused:
        print(f"\n{', '.join(refused)}: not trusted, so setup was not run. Remove the worktree:")
        print(f"  mise run run worktree:remove {slug}")
        return 1
    if not ready:
        print(
            f"\nsetup failed in {path}. The worktree exists but is not usable. "
            f"Fix setup there, or remove it:\n  mise run worktree:remove {slug}",
            file=sys.stderr,
        )
        return 1

    # CLAIMED ONCE SET UP (D.524): the claim is a push, and the new worktree's own pre-push hook
    # runs under the environment setup gives it, so a claim made before setup was refused.
    # THE STEP IS PLANNED IN THE NEW WORKTREE (F.279, D.727), before its branch is claimed.
    if plan is not None and plan_in(path, plan) != 0:
        print(f"plan:add failed in {path}; remove it: mise run run worktree:remove {slug}")
        return 1
    claim(path, branch)
    print(f"\nnext:\n  cd {path}")
    return 0


def _resolve(ref: str) -> str | None:
    """The commit a ref names, peeled through an annotated tag, or None (D.503)."""
    found = git_run(
        "rev-parse",
        "--verify",
        "--quiet",
        "--end-of-options",
        f"{ref}^{{commit}}",
        cwd=ROOT,
    )
    return found.stdout.strip() if found.returncode == 0 else None


def cmd_inspect(slug: str, ref: str) -> int:
    """Check a tag or commit out detached beside the clone, to be read and nothing else (D.503).

    NO BRANCH, so nothing can be committed onto it or pushed from it by mistake, and NO SETUP OR
    TRUST: an old revision's config never runs here, since source:port only reads its files. The
    ref is resolved to its commit first, through an annotated tag, and that commit is what is
    checked out, so what is read is exactly what was verified.
    """
    if not slug or not all(character.isalnum() or character == "-" for character in slug):
        raise SystemExit(f"slug must be lowercase kebab-case: {slug!r}")
    if not ref or ref.startswith("-"):
        raise SystemExit(f"refusing {ref!r}: a ref is never option-shaped")
    path = sibling_path(f"inspect-{slug}")
    if path.exists():
        raise SystemExit(
            f"{path} already exists. Remove it first: mise run run worktree:remove inspect-{slug}"
        )
    _git("fetch", "origin", "--prune", "--quiet")
    commit = _resolve(ref)
    if commit is None:
        raise SystemExit(f"refusing: {ref} names no commit in this repository")
    failure = add_filled(ROOT, path, None, commit, unprovisioned)
    if failure is not None:
        raise SystemExit(f"refusing: {failure}")
    print(f"inspecting {ref} ({commit[:12]}) at {path}, detached, with no setup")
    print(f"remove it with: mise run run worktree:remove inspect-{slug}")
    return 0


def cmd_list() -> int:
    for worktree in parse_worktrees():
        branch = worktree.get("branch", "").removeprefix("refs/heads/") or "(detached)"
        flags = [f for f in ("locked", "prunable") if f in worktree]
        suffix = f"  [{', '.join(flags)}]" if flags else ""
        print(f"{worktree['worktree']}  {branch}{suffix}")
    return 0


def _settle_environment(path: Path, before: str) -> None:
    """THE ENVIRONMENT FOLLOWS THE LOCK, as sync's does after a pull (D.38, D.103).

    Called only once a merge FINISHES: mid-merge the lock may hold conflict markers. A lock
    that changed but would not install fails the refresh, since success would then describe an
    environment that no longer matches its lock. follow_lock is read from env_sync at call time,
    so sync and refresh share one function and one point of proof.
    """
    import env_sync

    synced = env_sync.follow_lock(path, before)
    if synced.lock_changed and not synced.installed:
        raise SystemExit(
            f"refreshed {path}, but uv.lock changed and uv sync --locked exited "
            f"{synced.install_exit_code}: the environment no longer matches the lock"
        )


def _trust(path: Path) -> machine_trust.TrustDecision:
    """The one trust (D.293): this checkout's mise.toml, gated, then trusted by its own path."""
    return machine_trust.trust(path, (path / "mise.toml").read_text(encoding="utf-8"))


def _retrust_if_rewritten(path: Path, before: str) -> None:
    """A finished refresh that changed mise.toml re-trusts it, or fails (D.293, recsys A.122).

    Under paranoid mode mise binds trust to a config's content, so a merge that rewrites
    mise.toml leaves the checkout untrusted, and every task in it refused.
    """
    diff = git_run(
        "diff",
        "--quiet",
        "--end-of-options",
        before,
        "HEAD",
        "--",
        "mise.toml",
        cwd=path,
    )
    if diff.returncode == 0:
        return
    decision = _trust(path)
    if not decision.trusted:
        raise SystemExit(
            f"refreshed {path}, but its changed mise.toml is not trusted: "
            f"run mise run run machine:trust {path}"
        )


def refresh_stopped(path: Path, slug: str) -> str:
    """What a stopped refresh tells its operator: every way on is a recorded task."""
    return (
        f"merge stopped in {path}. Read the conflicts with "
        f"`mise run run worktree:conflicts {slug}`, resolve them, then "
        f"`mise run run worktree:continue {slug}` to record the merge commit."
    )


def refresh(path: Path, slug: str, steps: tuple[str, ...]) -> int:
    """Merge current origin/develop into the branch checked out at `path` (D.298).

    A MERGE, NEVER A REBASE. A rebase replaces every commit of the branch, so one already
    pushed would have to be forced, and every worktree, CI run and trailer naming the old
    commits would point at nothing (D.297). A merge keeps each commit and records the
    integration as one more, so history only grows. --no-ff records it even when the branch
    could fast-forward; -m names the branch's plan step (D.373), so no editor opens and the
    commit-msg hook accepts the merge commit, as git's own message, naming no step, never was.

    REPORT AN OBSERVED STATE CHANGE, NOT PARSED OUTPUT. git writes its progress to stderr, so
    a version that read stdout once reported a worktree three PRs behind as current. Comparing
    SHAs before and after is plumbing, and it cannot describe something that did not happen.
    """
    _git("fetch", "origin", "--prune", "--quiet", cwd=path)
    before = git_run("rev-parse", "HEAD", cwd=path).stdout.strip()
    message = merge_message(f"feature/{slug}", steps)
    # HELD, TRUSTED, THEN COMMITTED (D.451): --no-commit keeps git from committing, and so from
    # running commit-msg, until machine_trust.trust_merged has trusted every config the merge
    # changed, as worktree:continue trusts them before committing a merge that stopped.
    result = git_run("merge", "--no-ff", "--no-commit", "origin/develop", cwd=path)
    if result.returncode != 0:
        print((result.stdout + result.stderr).strip(), file=sys.stderr)
        raise SystemExit(refresh_stopped(path, slug))
    if git_run("rev-parse", "-q", "--verify", "MERGE_HEAD", cwd=path).returncode == 0:
        machine_trust.trust_merged(path)
        recorded = git_run("commit", "-m", message, cwd=path)
        if recorded.returncode != 0:
            reason = (recorded.stdout + recorded.stderr).strip()
            raise SystemExit(f"refreshed {path}, but its merge commit was refused: {reason}")
    after = git_run("rev-parse", "HEAD", cwd=path).stdout.strip()
    target = git_run("rev-parse", "origin/develop", cwd=path).stdout.strip()
    _settle_environment(path, before)
    _retrust_if_rewritten(path, before)
    if before == after:
        print(f"{path} already contained origin/develop ({target[:12]})")
    else:
        print(f"{path}: {before[:12]} -> {after[:12]} (merged {target[:12]})")
    return 0


def _base_steps(path: Path, branch: str) -> tuple[str, ...]:
    """F.280: the steps origin/develop's plan builds on `branch`, fetched first; none if unread.

    A branch cut before develop planned its step holds a plan naming none of them, so the merge
    that brings develop in names the step develop built on it instead.
    """
    _git("fetch", "origin", "--prune", "--quiet", cwd=path)
    return worktree_request.develop_steps(branch, path) or ()


def merge_steps(path: Path, slug: str) -> tuple[str, ...]:
    """Every step the worktree's own plan builds on its branch; refused if none (D.458)."""
    branch = f"feature/{slug}"
    steps = branch_steps(branch, path) or _base_steps(path, branch)
    if not steps:
        raise SystemExit(
            f"refusing: no plan step in {path} names {branch}, "
            "so no merge commit could name one; plan the step with branch set to it"
        )
    return steps


def _plan_unreadable(path: Path, error: ValidationError) -> int:
    """D.483: a branch plan this checkout's plan model cannot read is refused as data."""
    named = [
        ".".join(str(part) for part in one["loc"]) + f": {one['msg']}" for one in error.errors()
    ]
    refused = CommandOutcome.model_validate(
        {
            "command": "worktree:refresh",
            "outcome": "refused",
            "code": "plan_unreadable",
            "message": f"refusing: {path}'s plan is not one this checkout's plan model can read",
            "data": {"path": str(path), "errors": named},
        }
    )
    print(refused.model_dump_json(indent=2))
    return 2


def cmd_refresh(slug: str) -> int:
    """Bring the worktree's branch current by merging origin/develop into it (D.298).

    The guards stay here; refresh() does the merge, so it can be proven on any repository.

    REFUSES ON A DIRTY TREE rather than stashing: a stash hides work in a place nobody
    created and may not look for, and a merge over uncommitted changes can mix them in.
    """
    path = sibling_path(slug)
    if not path.exists():
        raise SystemExit(f"{path} does not exist")

    branch = f"feature/{slug}"
    if branch in {"feature/develop", "feature/main"} or slug in {"develop", "main"}:
        # Never refresh an integration branch. Unreachable via the slug form, and
        # stated so the constraint is a rule rather than an accident of naming.
        raise SystemExit(f"refusing: {branch} is an integration branch, not a feature branch")

    status = subprocess.run(
        ["git", "status", "--porcelain", "-z"],
        capture_output=True,
        check=False,
        cwd=path,
        env=scrubbed_env(),
    )
    if status.stdout.strip(b"\0"):
        raise SystemExit(
            f"refusing: {path} has uncommitted changes.\n"
            "Commit or discard them first -- merging over a dirty tree can mix "
            "them into the merge, and a stash hides the work where you may not look."
        )

    try:
        steps = merge_steps(path, slug)
    except ValidationError as unreadable:
        return _plan_unreadable(path, unreadable)
    return refresh(path, slug, steps)


def _kept(branch: str, why: str) -> int:
    """The branch stays; the reader is told why, and the governed way to retire it."""
    print(
        f"worktree removed, but branch {branch} was kept: {why}\n"
        "Merge it; or, if a plan step superseded it, retire it: "
        f"mise run run branches:retire {branch} <step>",
        file=sys.stderr,
    )
    return 1


def _delete_branch(branch: str) -> int:
    """branch -d, never -D, and only once origin/develop contains the branch (D.229)."""
    # -d JUDGES A PUSHED BRANCH AGAINST ITS UPSTREAM, so it proves a push, never a merge.
    proven = git_run(
        "merge-base",
        "--is-ancestor",
        "--end-of-options",
        branch,
        DEVELOP,
        cwd=ROOT,
    )
    if proven.returncode != 0:
        return _kept(branch, f"{DEVELOP} does not contain it")
    result = git_run("branch", "-d", "--end-of-options", branch, cwd=ROOT)
    if result.returncode != 0:
        return _kept(branch, f"git branch -d refused: {result.stderr.strip()}")

    print(f"deleted branch {branch}")
    return 0


def _registered(path: Path) -> bool:
    """Whether git still registers this folder as a worktree (D.241)."""
    resolved = path.resolve()
    return any(Path(entry["worktree"]).resolve() == resolved for entry in parse_worktrees())


def _detached(path: Path) -> bool:
    """Whether git records this worktree with a detached HEAD: an inspection (D.503)."""
    resolved = path.resolve()
    return any(
        Path(entry["worktree"]).resolve() == resolved and "detached" in entry
        for entry in parse_worktrees()
    )


def _orphan_differs(path: Path, branch: str, root: Path = ROOT) -> str | None:
    """None when an unregistered folder holds exactly its branch plus ignored files (D.241).

    THE PROOF RUNS ON A TEMPORARY INDEX read from the branch tip, the way git's own stash
    compares a tree, so no worktree's real index is read or written. Every git call's exit
    code is checked: a comparison that failed never reads as nothing differing.
    """
    tree = ("--work-tree", str(path))
    with tempfile.TemporaryDirectory() as scratch:
        index = Path(scratch) / "index"
        read = git_run(*tree, "read-tree", "--end-of-options", branch, cwd=root, index=index)
        if read.returncode != 0:
            return f"{branch} could not be read: {read.stderr.strip()}"
        git_run(*tree, "update-index", "-q", "--refresh", cwd=root, index=index)
        changed = git_run(*tree, "diff-files", "--name-only", cwd=root, index=index)
        if changed.returncode != 0:
            return f"its files could not be compared: {changed.stderr.strip()}"
        if changed.stdout.strip():
            return f"files differ from {branch}: {changed.stdout.split()}"
        extra = git_run(*tree, "ls-files", "--others", "--exclude-standard", cwd=root, index=index)
        if extra.returncode != 0:
            return f"its untracked files could not be listed: {extra.stderr.strip()}"
        if extra.stdout.strip():
            return f"files {branch} never had: {extra.stdout.split()}"
    return None


def _remove_orphan(path: Path, branch: str) -> int:
    """Remove a folder git no longer registers, only once it is proven to hold its branch.

    git can drop a worktree's registration and still fail to delete its folder (D.241), and
    a folder git no longer knows routes every git command run inside it to the main checkout.
    """
    found = git_run("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=ROOT)
    if found.returncode != 0:
        print(
            f"refusing to remove {path}: git no longer registers it, and without {branch} "
            "nothing proves what it holds",
            file=sys.stderr,
        )
        return 1
    differs = _orphan_differs(path, branch)
    if differs is not None:
        print(
            f"refusing to remove {path}, which git no longer registers: {differs}",
            file=sys.stderr,
        )
        return 1
    try:
        shutil.rmtree(path)
    except OSError as failure:
        print(f"could not remove {path}: {failure}", file=sys.stderr)
        return 1
    print(f"removed {path}, which git no longer registered")
    _git("worktree", "prune")
    return _delete_branch(branch)


def cmd_remove(slug: str) -> int:
    path = sibling_path(slug)
    branch = f"feature/{slug}"

    if not path.exists():
        # ALREADY GONE IS THE END STATE, NOT AN ERROR (D.105). prune removes only registrations
        # whose directories are missing; the branch, if any, goes exactly as below: branch -d.
        _git("worktree", "prune")
        found = git_run("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=ROOT)
        if found.returncode == 1:
            print(f"{path} already removed; branch {branch} already deleted")
            return 0
        if found.returncode != 0:
            raise SystemExit(
                f"could not tell whether {branch} exists: rev-parse exited {found.returncode}"
            )
        print(f"{path} already removed")
        return _delete_branch(branch)

    if not _registered(path):
        return _remove_orphan(path, branch)

    # AN INSPECTION HAS NO BRANCH (D.503): read while git still records the worktree, and then
    # nothing is proven, kept or deleted for a branch that never existed.
    detached = _detached(path)
    _git("worktree", "remove", str(path))
    print(f"removed {path}")
    if detached:
        return 0
    return _delete_branch(branch)


def main() -> int:
    match sys.argv[1:]:
        case ["list"]:
            return cmd_list()
        case ["adopt", slug]:
            return cmd_adopt(slug)
        case ["add", slug]:
            return cmd_add(slug)
        case ["add", slug, "--plan", spec]:
            return cmd_add(slug, None, Path(spec))
        case ["add", slug, base, "--plan", spec]:
            return cmd_add(slug, base, Path(spec))
        case ["add", slug, base]:
            return cmd_add(slug, base)
        case ["inspect", slug, ref]:
            return cmd_inspect(slug, ref)
        case ["refresh", slug]:
            return cmd_refresh(slug)
        case ["remove", slug]:
            return cmd_remove(slug)
        case other:
            usage = (
                "usage: worktree.py add <slug> [base] [--plan <spec>]"
                "|inspect|list|refresh|remove [slug] [ref]"
            )
            raise SystemExit(f"{usage}  (got {other})")


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
