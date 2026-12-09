# tests/test_clone_fresh.py
"""clone:fresh makes a fresh clone of the hub from origin, beside the old checkout (D.634).

A checkout from before a history rewrite still holds the old commits, and git will not
fast-forward it to the rewritten develop. The fix is a new clone over git's transport,
never a local copy that hardlinks or borrows the old objects, into a directory that
does not exist yet.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "clone_fresh.py"
IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *IDENTITY, *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _origin(tmp_path: Path) -> tuple[Path, Path]:
    """A bare origin with develop and a tag, and an old checkout with a commit origin lacks."""
    old = tmp_path / "old"
    old.mkdir()
    _git(old, "init", "--initial-branch=develop")
    (old / "README.md").write_text("hub\\n", encoding="utf-8")
    _git(old, "add", "README.md")
    _git(old, "commit", "-m", "chore: start")
    _git(old, "tag", "v1")
    origin = tmp_path / "origin.git"
    _git(tmp_path, "clone", "--bare", "--no-local", str(old), str(origin))
    (old / "stale.txt").write_text("stale\\n", encoding="utf-8")
    _git(old, "add", "stale.txt")
    _git(old, "commit", "-m", "chore: history origin no longer holds")
    return origin, old


def _clone(origin: Path, into: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--origin", str(origin), "--into", str(into), "--no-setup"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _refs(repo: Path, prefix: str) -> dict[str, str]:
    listed = _git(repo, "for-each-ref", "--format=%(refname) %(objectname)", prefix)
    return dict(line.split(" ", 1) for line in listed.splitlines())


def test_a_fresh_clone_holds_only_origin_refs(tmp_path: Path) -> None:
    origin, old = _origin(tmp_path)
    stale = _git(old, "rev-parse", "HEAD")
    into = tmp_path / "fresh"

    done = _clone(origin, into)

    assert done.returncode == 0, done.stdout + done.stderr
    heads = {
        ref.removeprefix("refs/heads/"): sha for ref, sha in _refs(origin, "refs/heads").items()
    }
    tracked = {
        ref.removeprefix("refs/remotes/origin/"): sha
        for ref, sha in _refs(into, "refs/remotes/origin").items()
        if ref != "refs/remotes/origin/HEAD"
    }
    assert tracked == heads
    assert _refs(into, "refs/tags") == _refs(origin, "refs/tags")
    assert not (into / ".git" / "objects" / "info" / "alternates").exists()
    missing = subprocess.run(
        ["git", "cat-file", "-e", f"{stale}^{{commit}}"],
        cwd=into,
        capture_output=True,
        text=True,
        check=False,
    )
    assert missing.returncode != 0, "the old checkout's commit came with the clone"


def test_an_existing_directory_is_refused(tmp_path: Path) -> None:
    origin, _ = _origin(tmp_path)
    into = tmp_path / "taken"
    into.mkdir()
    (into / "keep.txt").write_text("mine\\n", encoding="utf-8")

    done = _clone(origin, into)

    assert "ERR_CLONE_FRESH_DESTINATION_EXISTS" in done.stdout, done.stdout + done.stderr
    assert done.returncode != 0
    assert sorted(path.name for path in into.iterdir()) == ["keep.txt"]


def test_a_fresh_clone_is_on_develop_whatever_the_default(tmp_path: Path) -> None:
    origin, _ = _origin(tmp_path)
    _git(origin, "branch", "main", "develop")
    _git(origin, "symbolic-ref", "HEAD", "refs/heads/main")
    into = tmp_path / "fresh"

    done = _clone(origin, into)

    assert done.returncode == 0, done.stdout + done.stderr
    assert _git(into, "branch", "--show-current") == "develop"
