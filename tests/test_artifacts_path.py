# tests/test_artifacts_path.py
"""artifacts:path reports the main checkout's evidence folder from any worktree (D.340).

Ported from cs1090a-data-science and cs1090a-recsys. A linked worktree's ignored files are
deleted with it, so evidence is recorded into the main checkout's .artifacts, which outlives it.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false")


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *IDENTITY, *args], cwd=repo, capture_output=True, text=True, check=True)


def test_artifacts_path_reports_the_main_checkouts_folder_and_creates_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """From a linked worktree, the envelope names the main checkout's .artifacts, still absent."""
    import artifacts_path

    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "first")
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", "--detach", str(linked))
    monkeypatch.setattr(artifacts_path, "ROOT", linked)
    assert artifacts_path.main() == 0
    outcome = json.loads(capsys.readouterr().out)
    assert outcome["data"]["path"] == str(repo.resolve() / ".artifacts"), outcome
    assert not (repo / ".artifacts").exists()


def test_artifacts_path_refuses_a_bare_main_by_its_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A bare main repository is refused by the policy's own code, never given a folder."""
    import artifacts_path

    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "first")
    bare = tmp_path / "bare.git"
    _git(tmp_path, "clone", "-q", "--bare", str(repo), str(bare))
    linked = tmp_path / "linked"
    _git(bare, "worktree", "add", "-q", "--detach", str(linked))
    monkeypatch.setattr(artifacts_path, "ROOT", linked)
    assert artifacts_path.main() != 0
    outcome = json.loads(capsys.readouterr().out)
    assert outcome["code"] == "artifacts_path_refused", outcome
    assert "[ERR_ARTIFACTS_PATH_BARE]" in outcome["message"], outcome


def test_only_git_observe_asks_git_for_the_common_dir() -> None:
    """One typed place answers where the main checkout is, so no copy can guess differently."""
    askers = sorted(
        path.name
        for path in (ROOT / "scripts").glob("*.py")
        if "--git-common-dir" in path.read_text(encoding="utf-8")
    )
    assert askers == ["git_observe.py"], askers
