# tests/test_ignored_caches.py
# The repository ignores the type gates' caches itself, killed run or not (D.463).
#
# mypy hides its cache only behind a .gitignore it writes into the cache directory when a run
# finishes. A type gate killed at its deadline never writes it, so the repository's own rules
# must ignore the cache, or one killed run leaves untracked files that refuse every refresh.

from __future__ import annotations

from pathlib import Path

from gitenv import git

ROOT = Path(__file__).resolve().parent.parent
KILLED = ".mypy_cache/darwin/3.12/cache.0.db"


def test_a_type_gate_cache_is_ignored_even_when_its_run_was_killed(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".mypy_cache" / "darwin" / "3.12").mkdir(parents=True)
    rules = (ROOT / ".gitignore").read_text(encoding="utf-8")
    (repo / ".gitignore").write_text(rules, encoding="utf-8")
    (repo / KILLED).write_bytes(b"")
    assert git("init", "-q", cwd=repo).returncode == 0
    verdict = git("check-ignore", "-q", "--", KILLED, cwd=repo)
    assert verdict.returncode == 0, f"{KILLED} is not ignored by the repository's .gitignore"
