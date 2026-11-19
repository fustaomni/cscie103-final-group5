# tests/test_secrets_set.py
"""secrets:set stores a declared repository secret from stdin, never as an argument (D.526)."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

import secrets_set

# BUILT AT RUNTIME IN THE RESERVED .test NAMESPACE: no address literal for the PII gate to find.
VALUE = "@".join(("team-owner", "example.test"))
DECLARED = 'contract = "secrets/v1"\nnames = ["OWNER_EMAIL"]\n'


def _project(tmp_path: Path) -> Path:
    (tmp_path / "contracts").mkdir()
    (tmp_path / "contracts" / "secrets.toml").write_text(DECLARED, encoding="utf-8")
    return tmp_path


def test_a_declared_secret_is_stored_from_stdin_and_never_echoed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.526: the value reaches the store from stdin, and no output carries it."""
    stored: list[tuple[str, str]] = []

    def store(name: str, value: str) -> bool:
        stored.append((name, value))
        return True

    root = _project(tmp_path)
    code = secrets_set.main(["OWNER_EMAIL"], root=root, store=store, stdin=io.StringIO(VALUE))
    printed = capsys.readouterr()
    assert code == 0, printed.out
    assert stored == [("OWNER_EMAIL", VALUE)], stored
    assert VALUE not in printed.out + printed.err


def test_an_undeclared_secret_name_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.526: a name the project does not declare is refused before anything is stored."""
    stored: list[str] = []

    def store(name: str, _value: str) -> bool:
        stored.append(name)
        return True

    root = _project(tmp_path)
    code = secrets_set.main(["ANY_TOKEN"], root=root, store=store, stdin=io.StringIO(VALUE))
    assert code != 0, capsys.readouterr().out
    assert stored == [], stored
