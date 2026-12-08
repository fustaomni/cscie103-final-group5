# tests/test_clone_lineage.py
"""A checkout that does not descend from the lineage epoch is refused (D.635).

After a history rewrite, contracts/lineage.toml names the epoch: a commit of the rewritten
history. A checkout whose HEAD does not descend from it was cut before the rewrite, and its next
push would republish the old history, so it is refused before anything leaves the machine.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import clone_lineage

IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false")


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *IDENTITY, *args], cwd=repo, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _repo(path: Path, message: str) -> tuple[Path, str]:
    """A repository holding one commit, and that commit's id."""
    path.mkdir()
    _git(path, "init", "-q", "-b", "develop")
    _git(path, "commit", "-q", "--allow-empty", "-m", message)
    return path, _git(path, "rev-parse", "HEAD")


def _lineage(tmp_path: Path, epoch: str) -> Path:
    contract = tmp_path / "lineage.toml"
    contract.write_text(f'contract = "clone-lineage/v1"\nepoch = "{epoch}"\n', encoding="utf-8")
    return contract


def _outcome(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    return dict(json.loads(capsys.readouterr().out or "{}"))


def test_a_checkout_without_the_epoch_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """HEAD cut before the rewrite does not descend from the epoch, so it is refused (D.635)."""
    _, epoch = _repo(tmp_path / "rewritten", "epoch")
    old, _ = _repo(tmp_path / "old", "before the rewrite")
    contract = _lineage(tmp_path, epoch)
    assert clone_lineage.main(["--repo", str(old), "--lineage", str(contract)]) == 2
    said = str(_outcome(capsys).get("message", ""))
    assert f"does not descend from lineage epoch {epoch}" in said, said


def test_a_checkout_with_the_epoch_proceeds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """HEAD at or after the epoch holds the rewritten lineage, so the push proceeds (D.635)."""
    repo, epoch = _repo(tmp_path / "fresh", "epoch")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "after the epoch")
    contract = _lineage(tmp_path, epoch)
    assert clone_lineage.main(["--repo", str(repo), "--lineage", str(contract)]) == 0
    assert _outcome(capsys).get("code") == "lineage_held"
