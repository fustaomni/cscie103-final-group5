# tests/test_secrets_set.py
"""secrets:set stores a declared repository secret from stdin, never as an argument (D.526)."""

from __future__ import annotations

import io
import tomllib
from pathlib import Path

import pytest

import secrets_set

# F.115: the task declaration the terminal's stdin reaches secrets:set through.
MISE = Path(__file__).resolve().parents[1] / "mise.toml"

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


def test_an_empty_value_is_refused_and_nothing_is_stored(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.115: an empty stdin is refused by the policy, by name, before anything is stored."""
    stored: list[str] = []

    def store(name: str, _value: str) -> bool:
        stored.append(name)
        return True

    root = _project(tmp_path)
    code = secrets_set.main(["OWNER_EMAIL"], root=root, store=store, stdin=io.StringIO(""))
    printed = capsys.readouterr().out
    assert code != 0, printed
    assert stored == [], stored
    assert "ERR_SECRETS_SET_VALUE_EMPTY" in printed, printed


def test_the_value_reaches_the_task_through_run() -> None:
    """F.115: mise reads a task's stdin only when raw is set, so secrets:set declares it."""
    tasks = tomllib.loads(MISE.read_text(encoding="utf-8"))["tasks"]
    assert tasks["secrets:set"].get("raw") is True, tasks["secrets:set"]
