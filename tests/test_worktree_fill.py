# tests/test_worktree_fill.py
"""A worktree is added and filled with no ref update before its environment exists (D.500).

git worktree add finishes a new worktree with reset --hard, a ref transaction run inside it
once its files exist. A reference-transaction job that needs the worktree's own environment
fails there, and git aborts the add. --no-checkout skips that reset; the environment is
provisioned; read-tree --reset -u fills the files, and it moves no ref.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from nonvacuous import nonempty

IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
NEWLINE = chr(10)
HOOK = NEWLINE.join(
    (
        "#!/bin/sh",
        "if [ -f lefthook.yml ] && [ ! -f .provisioned ]; then exit 1; fi",
        "exit 0",
        "",
    )
)


@pytest.fixture(autouse=True)
def _bare_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """No global git config, as on a bare CI runner."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *IDENTITY, *args], cwd=repo, capture_output=True, text=True, check=False
    )


def _provision(path: Path) -> None:
    (path / ".provisioned").touch()


def _repo(tmp_path: Path) -> Path:
    """One commit holding lefthook.yml, and a hook refusing in any unprovisioned tree."""
    repo = tmp_path / "repo"
    repo.mkdir()
    assert _git(repo, "init", "-q", "-b", "main").returncode == 0
    (repo / "lefthook.yml").write_text("{}" + NEWLINE, encoding="utf-8")
    assert _git(repo, "add", "lefthook.yml").returncode == 0
    assert _git(repo, "commit", "-q", "-m", "base").returncode == 0
    _provision(repo)
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    hook = hooks / "reference-transaction"
    hook.write_text(HOOK, encoding="utf-8")
    hook.chmod(0o755)
    return repo


def test_a_plain_add_is_refused_by_a_hook_needing_the_environment(tmp_path: Path) -> None:
    """The cause: worktree add's own reset runs the hook in a filled, unprovisioned tree."""
    repo = _repo(tmp_path)
    added = _git(repo, "worktree", "add", "--detach", str(tmp_path / "plain"), "HEAD")
    assert added.returncode != 0, added.stdout + added.stderr


def test_a_worktree_is_filled_with_no_ref_update_before_its_environment(tmp_path: Path) -> None:
    """D.500: added unfilled, provisioned, then filled by read-tree, which moves no ref."""
    from worktree_fill import add_filled

    repo = _repo(tmp_path)
    target = tmp_path / "filled"
    failure = add_filled(repo, target, ("--detach",), "HEAD", _provision)
    assert failure is None, failure
    assert (target / "lefthook.yml").is_file()
    assert _git(target, "diff", "--quiet", "HEAD").returncode == 0


def test_every_worktree_is_added_through_the_fill() -> None:
    """D.500: no script but worktree_fill adds a worktree, so none is added filled."""
    scripts = Path(__file__).resolve().parent.parent / "scripts"
    adding = [
        path.name
        for path in nonempty(sorted(scripts.glob("*.py")))
        if path.name != "worktree_fill.py"
        and '"worktree", "add"' in path.read_text(encoding="utf-8")
    ]
    assert adding == [], adding
