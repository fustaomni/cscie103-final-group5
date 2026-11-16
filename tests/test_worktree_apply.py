# tests/test_worktree_apply.py
"""worktree:apply applies a spec to the worktree a slug names, from outside it (D.374).

A refresh that stops on a conflicted mise.toml leaves a worktree where mise cannot start, so no
task can run inside it. git -C is the established answer: run as if started in another directory.
worktree:conflicts and worktree:continue already work that way; this is the edit between them.
"""

from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

import pytest

import worktree_apply

SPEC = r"""contract = "source-apply/v1"

[[operations]]
op = "replace"
path = "mise.toml"
anchor = "<<<<<<< HEAD\n"
replacement = ""
"""


def _worktree(tmp_path: Path) -> Path:
    """A repository whose mise.toml holds a conflict marker, as a stopped refresh leaves it."""
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=work, check=True)
    (work / "mise.toml").write_text("<<<<<<< HEAD\n[tasks.a]\n", encoding="utf-8")
    return work


def test_a_spec_is_applied_to_the_worktree_a_slug_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.374: from outside the worktree, as git -C; the conflicted mise.toml there is resolved."""
    work = _worktree(tmp_path)
    stdin = io.StringIO(SPEC)
    code = worktree_apply.main(["x", "-"], locate=lambda slug: work, stdin=stdin)
    assert code == 0, capsys.readouterr().out
    assert (work / "mise.toml").read_text(encoding="utf-8") == "[tasks.a]\n"


def test_a_slug_naming_no_worktree_is_refused_before_anything_is_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.374: nothing to aim at, so the spec is never read and nothing is written anywhere."""
    stdin = io.StringIO(SPEC)
    code = worktree_apply.main(["x", "-"], locate=lambda slug: tmp_path / "absent", stdin=stdin)
    assert code != 0
    assert json.loads(capsys.readouterr().out)["code"] == "worktree_missing"
    assert stdin.tell() == 0
