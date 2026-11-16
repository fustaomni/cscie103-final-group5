# tests/test_upstream_usage.py
"""Every --tip call is answered or refused as a tip request, never as a checkout (D.375).

upstream.main matched its arguments by length alone, and only the three-element --tip form had
a case of its own. --tip with only a source fell to the checkout case, which read --tip as the
source and refused it as option-shaped; --tip with an extra argument became a tree listing.
That blocked D.344's pin, and nothing proved main's routing, so these drive main itself.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

import upstream
from command_outcome import CommandOutcome

IDENTITY = ["-c", "user.name=proof", "-c", "user.email=proof"]
TIP_USAGE = "upstream:tip <repository-url-or-path> <branch>"


def _main(
    argv: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> tuple[int, CommandOutcome]:
    monkeypatch.setattr(sys, "argv", ["upstream.py", *argv])
    code = upstream.main()
    return code, CommandOutcome.model_validate_json(capsys.readouterr().out)


def _origin(tmp_path: Path) -> tuple[Path, str]:
    """A scratch repository whose develop holds one commit."""
    repo = tmp_path / "origin"
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet", "-b", "develop"], cwd=repo, check=True)
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    subprocess.run(["git", "add", "--", "a.txt"], cwd=repo, check=True)
    subprocess.run(["git", *IDENTITY, "commit", "--quiet", "-m", "first"], cwd=repo, check=True)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
    )
    return repo, head.stdout.strip()


def test_a_tip_with_only_a_source_is_refused_as_a_tip_request(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Refused by upstream:tip with its own usage, never read as a checkout of --tip."""
    code, outcome = _main(["--tip", "../somewhere"], monkeypatch, capsys)
    assert code != 0, outcome
    assert outcome.command == "upstream:tip", outcome
    assert outcome.code == "usage", outcome
    assert TIP_USAGE in outcome.message, outcome


def test_a_tip_with_an_extra_argument_is_refused_as_a_tip_request(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An extra argument is a malformed tip request, never a tree listing."""
    code, outcome = _main(["--tip", "../somewhere", "develop", "extra"], monkeypatch, capsys)
    assert code != 0, outcome
    assert outcome.command == "upstream:tip", outcome
    assert outcome.code == "usage", outcome
    assert TIP_USAGE in outcome.message, outcome


def test_a_tip_with_a_source_and_a_branch_still_resolves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The well-formed call is untouched: its branch resolves to the full commit."""
    repo, head = _origin(tmp_path)
    code, outcome = _main(["--tip", str(repo), "develop"], monkeypatch, capsys)
    assert code == 0, outcome
    assert outcome.code == "tip_resolved", outcome
    assert outcome.data["commit"] == head, outcome
