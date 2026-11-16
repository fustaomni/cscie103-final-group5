# tests/test_machine_trust_digests.py
"""machine:trust trusts each edited config at its own reviewed digest (D.477).

mise's paranoid mode binds trust to each file's content and trusts each file on its own, and
sha256sum -c checks each named file against its own digest, naming any that fails. A merge that
edits mise.toml and mise.ood.toml is admitted only when the reviewer names a digest for each; a
digest that matches no config is refused, and a config left unnamed still shows its diff.
"""

from __future__ import annotations

import hashlib
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

import machine_trust
from machine_trust import TrustDecision

MAIN = '[tasks.probe]\nrun = "true"\n'
FAS = '[tools]\ngh = "2.83.0"\n'
LISTED = "mise.ood.toml\x00"
EDITED = frozenset({"mise.toml", "mise.ood.toml"})


class _EditedGit:
    """git for a checkout whose mise.toml and mise.ood.toml are both edited since HEAD."""

    def __call__(self, *args: str, cwd: object = None) -> subprocess.CompletedProcess[str]:
        if args[:2] == ("ls-files", "-z"):
            return subprocess.CompletedProcess(list(args), 0, LISTED, "")
        if args[0] == "diff":
            return subprocess.CompletedProcess(list(args), 1, f"+edited {args[-1]}\n", "")
        return subprocess.CompletedProcess(list(args), 0, "", "")


def _gated(seen: list[tuple[str, bool]]) -> Callable[..., TrustDecision]:
    """A gate as trust applies it: an edited config needs the reviewer's allows."""

    def gated(
        checkout: Path,
        text: str,
        *,
        name: str = "mise.toml",
        allows: Callable[[str], bool] | None = None,
        **_: object,
    ) -> TrustDecision:
        allowed = allows(text) if allows is not None else name not in EDITED
        seen.append((name, allowed))
        config = str(checkout / name)
        return TrustDecision(config=config, sha256="0", committed=allowed, trusted=allowed)

    return gated


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, seen: list[tuple[str, bool]]
) -> None:
    (tmp_path / "mise.toml").write_text(MAIN, encoding="utf-8")
    (tmp_path / "mise.ood.toml").write_text(FAS, encoding="utf-8")
    monkeypatch.setattr(machine_trust, "git", _EditedGit())
    monkeypatch.setattr(machine_trust, "trust", _gated(seen))


def test_two_edited_configs_are_each_trusted_at_their_own_reviewed_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.477: one call names a digest for each edited config, and each is trusted at its own."""
    seen: list[tuple[str, bool]] = []
    _checkout(tmp_path, monkeypatch, seen)
    assert machine_trust.main([str(tmp_path), _digest(MAIN), _digest(FAS)]) == 0, seen
    assert ("mise.toml", True) in seen, seen
    assert ("mise.ood.toml", True) in seen, seen


def test_a_digest_matching_no_edited_config_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.477: a named digest no config hashes to is refused by name, and nothing is trusted."""
    seen: list[tuple[str, bool]] = []
    _checkout(tmp_path, monkeypatch, seen)
    assert machine_trust.main([str(tmp_path), _digest(MAIN), "f" * 64]) != 0
    assert "digest_unmatched" in capsys.readouterr().out
    assert seen == [], seen


def test_an_edited_config_left_unnamed_still_requires_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.477: a config whose digest was not named shows its diff and is not trusted."""
    seen: list[tuple[str, bool]] = []
    _checkout(tmp_path, monkeypatch, seen)
    assert machine_trust.main([str(tmp_path), _digest(MAIN)]) != 0
    assert "review_required" in capsys.readouterr().out
    assert ("mise.ood.toml", True) not in seen, seen
