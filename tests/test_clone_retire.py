# tests/test_clone_retire.py
"""clone:retire deletes a checkout cut before a history rewrite, once nothing is lost (D.639).

A clone from before a rewrite republishes the old history on its next pull and push, so it is
retired with every worktree registered to it: refused while a worktree holds uncommitted work or
a branch holds commits origin lacks, and a dry run unless --yes.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import clone_retire

IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *IDENTITY, *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _old_clone(tmp_path: Path) -> tuple[Path, Path]:
    """An origin, an old clone of it, and one worktree of that clone on feature/x."""
    seed = tmp_path / "seed"
    seed.mkdir()
    _git(seed, "init", "--initial-branch=develop")
    (seed / "README.md").write_text("hub\\n", encoding="utf-8")
    _git(seed, "add", "README.md")
    _git(seed, "commit", "-m", "chore: start")
    origin = tmp_path / "origin.git"
    _git(tmp_path, "clone", "--bare", "--no-local", str(seed), str(origin))
    old = tmp_path / "old"
    _git(tmp_path, "clone", "--no-local", str(origin), str(old))
    worktree = tmp_path / "old-x"
    _git(old, "worktree", "add", "-b", "feature/x", str(worktree))
    return old, worktree


def _outcome(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    return dict(json.loads(capsys.readouterr().out or "{}"))


def test_a_dirty_worktree_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Uncommitted work in any worktree of the clone stops the retirement (D.639)."""
    old, worktree = _old_clone(tmp_path)
    (worktree / "draft.txt").write_text("unsaved\\n", encoding="utf-8")
    assert clone_retire.main(["--checkout", str(old), "--yes"]) == 2
    said = str(_outcome(capsys).get("message", ""))
    assert f"{worktree} holds uncommitted work" in said, said
    assert old.exists() and worktree.exists()


def test_a_branch_whose_work_origin_lacks_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A commit origin has never seen is work the retirement would lose (D.639)."""
    old, worktree = _old_clone(tmp_path)
    (worktree / "work.txt").write_text("work\\n", encoding="utf-8")
    _git(worktree, "add", "work.txt")
    _git(worktree, "commit", "-m", "feat: work origin never saw")
    assert clone_retire.main(["--checkout", str(old), "--yes"]) == 2
    said = str(_outcome(capsys).get("message", ""))
    assert "feature/x holds work origin lacks" in said, said
    assert old.exists()


def test_a_dry_run_deletes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Without --yes the retirement is only planned, and every directory stays (D.639)."""
    old, worktree = _old_clone(tmp_path)
    assert clone_retire.main(["--checkout", str(old)]) == 0
    assert _outcome(capsys).get("code") == "retire_planned"
    assert old.exists() and worktree.exists()


def test_yes_removes_the_checkout_and_every_worktree(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With --yes and nothing to lose, the checkout and its worktrees are gone (D.639)."""
    old, worktree = _old_clone(tmp_path)
    assert clone_retire.main(["--checkout", str(old), "--yes"]) == 0
    assert _outcome(capsys).get("code") == "retired"
    assert not old.exists() and not worktree.exists()


def test_work_origin_holds_only_as_rewritten_does_not_stop_the_retirement(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Work origin holds only under a rewritten id is paired through commit-map/v1 (D.639)."""
    old, worktree = _old_clone(tmp_path)
    (worktree / "work.txt").write_text("work\n", encoding="utf-8")
    _git(worktree, "add", "work.txt")
    _git(worktree, "commit", "-m", "feat: work, first wording")
    _git(worktree, "push", "origin", "feature/x")
    rewriter = tmp_path / "rewriter"
    _git(tmp_path, "clone", "--no-local", str(tmp_path / "origin.git"), str(rewriter))
    _git(rewriter, "switch", "feature/x")
    _git(rewriter, "commit", "--amend", "-m", "feat: work, reworded")
    _git(rewriter, "push", "--force", "origin", "feature/x")
    _git(old, "fetch", "origin")
    assert clone_retire.main(["--checkout", str(old), "--yes"]) == 0, _outcome(capsys)
    assert not old.exists() and not worktree.exists()


def _fresh(tmp_path: Path) -> Path:
    """A fresh clone of the same origin, as clone:fresh makes one (D.680)."""
    fresh = tmp_path / "fresh"
    _git(tmp_path, "clone", "--no-local", str(tmp_path / "origin.git"), str(fresh))
    return fresh


def _holding(fresh: Path, branch: str, files: dict[str, str]) -> Path:
    """The fresh clone's worktree of a branch, holding files uncommitted as a port leaves them."""
    where = fresh.parent / f"fresh-{branch.replace('/', '-')}"
    _git(fresh, "worktree", "add", "-b", branch, str(where))
    for name, text in files.items():
        (where / name).write_text(text, encoding="utf-8")
    return where


def _retire(old: Path, fresh: Path) -> int:
    """clone:retire --fresh --yes, a usage refusal read as the exit code it carries."""
    try:
        return clone_retire.main(["--checkout", str(old), "--fresh", str(fresh), "--yes"])
    except SystemExit as stopped:
        return int(stopped.code or 0)


def test_a_dirty_worktree_the_fresh_clone_holds_identically_does_not_stop_the_retirement(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.680: uncommitted work the fresh clone holds byte for byte is not lost."""
    old, worktree = _old_clone(tmp_path)
    (worktree / "draft.txt").write_text("draft\n", encoding="utf-8")
    fresh = _fresh(tmp_path)
    _holding(fresh, "feature/x", {"draft.txt": "draft\n"})
    assert _retire(old, fresh) == 0, _outcome(capsys)
    assert not old.exists() and not worktree.exists()


def test_a_dirty_worktree_the_fresh_clone_holds_differently_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.680: other content in the fresh clone proves nothing, so the retirement stops."""
    old, worktree = _old_clone(tmp_path)
    (worktree / "draft.txt").write_text("draft\n", encoding="utf-8")
    fresh = _fresh(tmp_path)
    _holding(fresh, "feature/x", {"draft.txt": "other\n"})
    assert _retire(old, fresh) == 2
    said = str(_outcome(capsys).get("message", ""))
    assert f"{worktree} holds uncommitted work" in said, said
    assert old.exists() and worktree.exists()


def test_an_untracked_file_the_fresh_clone_lacks_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.680: an untracked file is content, so one the fresh clone lacks stops the retirement."""
    old, worktree = _old_clone(tmp_path)
    (worktree / "draft.txt").write_text("draft\n", encoding="utf-8")
    (worktree / "notes.txt").write_text("notes\n", encoding="utf-8")
    fresh = _fresh(tmp_path)
    _holding(fresh, "feature/x", {"draft.txt": "draft\n"})
    assert _retire(old, fresh) == 2
    said = str(_outcome(capsys).get("message", ""))
    assert f"{worktree} holds uncommitted work" in said, said
    assert old.exists() and worktree.exists()


def test_an_unpushed_branch_the_fresh_clone_holds_identically_does_not_stop_the_retirement(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.680: a commit origin lacks is not lost when the fresh clone holds its content."""
    old, worktree = _old_clone(tmp_path)
    (worktree / "work.txt").write_text("work\n", encoding="utf-8")
    _git(worktree, "add", "work.txt")
    _git(worktree, "commit", "-m", "feat: work origin never saw")
    fresh = _fresh(tmp_path)
    _holding(fresh, "feature/x", {"work.txt": "work\n"})
    assert _retire(old, fresh) == 0, _outcome(capsys)
    assert not old.exists()


def test_a_worktree_carried_beside_its_branch_is_found_by_its_twin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.680: work a port carried onto feature/x-carried is found under the twin's name."""
    old, worktree = _old_clone(tmp_path)
    (worktree / "draft.txt").write_text("draft\n", encoding="utf-8")
    fresh = _fresh(tmp_path)
    _holding(fresh, "feature/x-carried", {"draft.txt": "draft\n"})
    assert _retire(old, fresh) == 0, _outcome(capsys)
    assert not old.exists()


def test_a_branch_origin_deleted_since_the_last_fetch_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A remote-tracking ref fetched before origin dropped the branch proves nothing (D.641)."""
    old, worktree = _old_clone(tmp_path)
    (worktree / "work.txt").write_text("work\n", encoding="utf-8")
    _git(worktree, "add", "work.txt")
    _git(worktree, "commit", "-m", "feat: work origin later dropped")
    _git(worktree, "push", "origin", "feature/x")
    _git(tmp_path / "origin.git", "branch", "-D", "feature/x")
    assert clone_retire.main(["--checkout", str(old), "--yes"]) == 2
    said = str(_outcome(capsys).get("message", ""))
    assert "feature/x holds work origin lacks" in said, said
    assert old.exists()
