# tests/test_commit_hooks.py
"""A real commit's hook output reaches its outcome (D.124).

The commit proofs hand execute_commit a fake git that returns lefthook's summary as its
output, success or failure. A real commit's hooks print through git itself, so these
proofs run git: a temporary repository whose pre-commit hook prints one summary line.
"""

from __future__ import annotations

from pathlib import Path

from commit import hook_jobs, run_git
from gitenv import git as scrubbed_git


def test_a_real_commit_reports_the_hook_jobs_git_ran(tmp_path: Path) -> None:
    """D.124: a real commit's hook output reaches the caller, whichever stream git gives it."""
    scrubbed_git("init", "-q", cwd=tmp_path)
    hook = tmp_path / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho '\u2714\ufe0f lint (0.01 seconds)'\n", encoding="utf-8")
    hook.chmod(0o755)
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    scrubbed_git("add", "a.txt", cwd=tmp_path)
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    hooks_here = ["-c", "core.hooksPath=.git/hooks"]
    code, output = run_git([*who, *hooks_here, "commit", "-m", "feat(x): a"], cwd=tmp_path)
    assert code == 0, output
    assert hook_jobs(output)[0] == ["lint"], output
