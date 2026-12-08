# scripts/template_update.py
"""template:update -- a generated project takes a newer template commit, pinned (D.273).

template:new generates a project pinned to a full commit sha, recorded with its source in the
project's .copier-answers.yml (D.54), and template:init commits that output unmodified, the
baseline copier update diffs against (D.58). This moves the project forward the same way: the
ref must be a full commit sha, the project a clean git repository on a feature branch that the
template generated. Python observes; policies/runs/template/update decides.

AS template:new RUNS COPIER: never waiting on a prompt, and the HTTPS source the answers record
reached over SSH, through template_new's own context. The update is committed naming the plan
step it serves, so it lands through the project's own review like any other change.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

import yaml
from copier import run_update
from pydantic import Field, ValidationError

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from gitenv import git
from spine import decide, enforce, evaluate, halted, reasons, refusal_code
from template_new import _non_interactive, _ssh

ROOT = Path(__file__).resolve().parent.parent
ENTRYPOINT = "data.runs.template.update.deny"
COMMAND = "template:update"
SUBJECT = "template_update"
POLICY = ROOT / "policies" / "runs" / "template" / "update"
USAGE = "usage: mise run run template:update <project> <ref> <step> | <project> --rollback"
ROLLBACK = "--rollback"
ROLLBACK_SUBJECT = "template_rollback"
ROLLBACK_POLICY = ROOT / "policies" / "runs" / "template" / "rollback"
ROLLBACK_ENTRYPOINT = "data.runs.template.rollback.deny"
ANSWERS = ".copier-answers.yml"
HTTPS = "https://"


class _Answers(Reading):
    """What a generated project's answers file says of where it came from."""

    commit: str | None = Field(default=None, alias="_commit")
    source: str | None = Field(default=None, alias="_src_path")


class UpdateRequest(Contract):
    """template-update/v1: the project as observed, and the commit it would move to."""

    CONTRACT_ID: ClassVar[str] = "template-update/v1"

    contract: Literal["template-update/v1"] = "template-update/v1"
    project: str
    ref: str
    step: str
    repository: bool
    clean: bool
    branch: str
    generated: bool
    current: str
    source: str


class RollbackRequest(Contract):
    """template-rollback/v1: a project an earlier update left half-updated, as observed."""

    CONTRACT_ID: ClassVar[str] = "template-rollback/v1"

    contract: Literal["template-rollback/v1"] = "template-rollback/v1"
    project: str
    repository: bool
    branch: str
    answers_changed: bool


def _repository(target: Path) -> bool:
    """Whether the target is inside a git work tree, as git itself says."""
    inside = git("rev-parse", "--is-inside-work-tree", cwd=target) if target.is_dir() else None
    return inside is not None and inside.returncode == 0 and inside.stdout.strip() == "true"


def _answers(project: Path) -> _Answers:
    """The project's answers, or none when it has no readable answers file."""
    path = project / ANSWERS
    if not path.is_file():
        return _Answers()
    try:
        return from_document(_Answers, yaml.safe_load(path.read_text(encoding="utf-8")))
    except (yaml.YAMLError, ValidationError):
        return _Answers()


def observe(project: Path, ref: str, step: str) -> UpdateRequest:
    """The project as it stands: a repository, clean, on which branch, generated from where."""
    target = project.expanduser().resolve()
    repository = _repository(target)
    status = git("status", "--porcelain", cwd=target) if repository else None
    clean = status is not None and status.returncode == 0 and status.stdout.strip() == ""
    branch = git("branch", "--show-current", cwd=target).stdout.strip() if repository else ""
    answers = _answers(target)
    return UpdateRequest(
        project=str(target),
        ref=ref,
        step=step,
        repository=repository,
        clean=clean,
        branch=branch,
        generated=bool(answers.commit and answers.source),
        current=answers.commit or "",
        source=answers.source or "",
    )


def _rewrite(source: str) -> tuple[str, str] | None:
    """The SSH transport for an HTTPS source, as template:new reaches it, or none."""
    if not source.startswith(HTTPS):
        return None
    return _ssh(source.removesuffix(".git")), source


def _commit(project: Path, ref: str, step: str) -> str:
    """Commit the update naming its step: empty when committed, else why not."""
    added = git("add", "--all", cwd=project)
    if added.returncode != 0:
        return added.stderr.strip() or "git add failed"
    message = f"chore(template): update to template commit {ref[:12]}\n\nPlan-Step: {step}"
    done = git("commit", "--quiet", "-m", message, cwd=project)
    return "" if done.returncode == 0 else (done.stderr.strip() or "git commit failed")


def _restore(project: Path) -> str:
    """Put the project back to its last commit: empty when restored, else why not.

    NEVER HALF-UPDATED (F.147). Copier has no rollback of its own. The policy took only a clean
    project, so every untracked file is the update's own and goes; ignored files (the venv,
    caches) were never the update's and stay, so clean runs without -x.
    """
    restored = git("restore", "--source=HEAD", "--staged", "--worktree", "--", ".", cwd=project)
    if restored.returncode != 0:
        return restored.stderr.strip() or "git restore failed"
    cleaned = git("clean", "-d", "--force", "--", ".", cwd=project)
    return "" if cleaned.returncode == 0 else (cleaned.stderr.strip() or "git clean failed")


def _undone(made: UpdateRequest, code: str, reason: str) -> int:
    """Refuse a failed update with the project put back as it was, or say it could not be."""
    unrestored = _restore(Path(made.project))
    if unrestored:
        reason = f"{reason}; the project could not be put back: {unrestored}"
    stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
    return enforce(announce(COMMAND, stopped, code, reason, made.model_dump(mode="json")))


def observe_rollback(project: Path) -> RollbackRequest:
    """The project as it stands: a repository, on which branch, its answers changed since HEAD."""
    target = project.expanduser().resolve()
    repository = _repository(target)
    branch = git("branch", "--show-current", cwd=target).stdout.strip() if repository else ""
    diff = git("diff", "--quiet", "HEAD", "--", ANSWERS, cwd=target) if repository else None
    return RollbackRequest(
        project=str(target),
        repository=repository,
        branch=branch,
        answers_changed=diff is not None and diff.returncode == 1,
    )


def _rollback(project: Path) -> int:
    """template:update <project> --rollback -- put a half-updated project back, or refuse.

    A PROJECT ALREADY LEFT HALF-UPDATED (F.147). Only uncommitted work that is a template update,
    its answers file changed since HEAD, is put back; any other uncommitted work is refused and
    kept, so the rollback never discards a change it did not make.
    """
    made = observe_rollback(project)
    observed = made.model_dump(mode="json")
    found = evaluate(made, ROLLBACK_SUBJECT, ROLLBACK_POLICY, ROLLBACK_ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "template_rollback_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    failed = _restore(Path(made.project))
    if failed:
        stopped = halted(ROLLBACK_SUBJECT, ROLLBACK_ENTRYPOINT, ROLLBACK_POLICY, failed)
        return enforce(announce(COMMAND, stopped, "rollback_failed", failed, observed))
    message = f"{made.project} put back to its last commit on {made.branch}"
    return enforce(announce(COMMAND, decision, "project_rolled_back", message, observed))


def main(argv: Sequence[str] | None = None) -> int:
    """template:update <project> <ref> <step> -- update, pinned, or refuse with every reason."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) == 2 and args[1] == ROLLBACK:
        return _rollback(Path(args[0]))
    if len(args) != 3:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    made = observe(Path(args[0]), args[1], args[2])
    observed = made.model_dump(mode="json")
    found = evaluate(made, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "template_update_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    try:
        with _non_interactive(_rewrite(made.source)):
            run_update(made.project, vcs_ref=made.ref, defaults=True, overwrite=True, quiet=True)
    except Exception as problem:
        reason = (str(problem).strip() or type(problem).__name__).splitlines()[0]
        return _undone(made, "update_failed", reason)
    failed = _commit(Path(made.project), made.ref, made.step)
    if failed:
        return _undone(made, "commit_failed", failed)
    message = f"{made.project} updated to {made.ref[:12]} on {made.branch}, naming {made.step}"
    return enforce(announce(COMMAND, decision, "project_updated", message, observed))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
