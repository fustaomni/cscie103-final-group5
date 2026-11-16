# tests/test_lineage_audit.py
"""No script runs a git command that rewrites lineage (D.297).

WHY: a rebase, an amend, a reset or a forced push replaces commits that other worktrees, CI runs,
signed records and plan trailers already name. Integration is by merge commit; undo is forward.

The repository's own scripts are judged for real; planted trees prove each form is refused, and
each form that leaves lineage alone is accepted. Planted sources are joined with chr(10): no
escape sequence crosses a layer (M60). They are parsed, never run.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from lineage_audit import judge, observe
from nonvacuous import nonempty

NEWLINE = chr(10)
REWRITES = (
    'git("rebase", "origin/develop")',
    'git_run("rebase", "origin/develop", cwd=path)',
    'subprocess.run(["git", "rebase", "--continue"], env=scrubbed_env())',
    'git(["commit", "--file", draft, *(["--amend"] if amend else [])])',
    'git("reset", "--soft", "HEAD~1")',
    'git("cherry-pick", "abc1234")',
    'git("filter-branch", "--all")',
    'git("filter-repo", "--path", "secret")',
    'git("update-ref", "refs/heads/feature/x", "abc1234")',
    'git("push", "--force", "origin", "feature/x")',
    'git("push", f"--force-with-lease=refs/heads/{branch}:{expected}", "origin", branch)',
    'git("push", "origin", "+feature/x:feature/x")',
    'argv = ["push", "origin", f"--force-with-lease=refs/heads/{branch}:{expected}", branch]',
)


def _planted(root: Path, *lines: str) -> Path:
    scripts = root / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    (scripts / "planted.py").write_text(NEWLINE.join(lines) + NEWLINE, encoding="utf-8")
    return root


def test_the_repository_rewrites_no_lineage() -> None:
    inventory = observe()
    assert inventory.files_scanned > 0, inventory
    decision = judge()
    assert decision.action == "proceed", (decision, inventory)


@pytest.mark.parametrize("call", nonempty(REWRITES))
def test_every_rewriting_form_is_refused(tmp_path: Path, call: str) -> None:
    decision = judge(_planted(tmp_path, call))
    assert decision.action == "refuse", (call, decision)
    assert decision.reason_code == "ERR_LINEAGE_REWRITTEN", (call, decision)


def test_an_abort_and_a_worktree_removal_are_accepted(tmp_path: Path) -> None:
    """Discarding a rewrite, removing a folder, observing, merging and a plain push all pass."""
    root = _planted(
        tmp_path,
        'git("rebase", "--abort")',
        'git(root, "worktree", "remove", "--force", str(snapshot))',
        'landed = upload(target, force="--force" in args)',
        'stopped = operation == "rebase"',
        'git("merge", "--no-ff", "origin/develop")',
        'git("push", "origin", "feature/x")',
        'operations = (("rebase-merge", "rebase"), ("MERGE_HEAD", "merge"))',
        'argv = ["push", "origin", "feature/x"]',
    )
    assert observe(root).files_scanned > 0
    decision = judge(root)
    assert decision.action == "proceed", decision
