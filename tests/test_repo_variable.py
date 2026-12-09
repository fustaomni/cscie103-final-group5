# tests/test_repo_variable.py
"""F.185: repo:variable sets only a declared, non-reserved Actions variable with a value.

Only gh is faked: the setter records what would reach gh variable set, and the real
runs.repo_variable policy judges every call.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import repo_variable

DECLARED = 'contract = "repo-variables/v1"\nvariables = ["RELEASER_LOGIN", "GITHUB_ACTOR"]\n'


def _root(tmp_path: Path) -> Path:
    (tmp_path / "contracts").mkdir()
    (tmp_path / "contracts" / "repo-variables.toml").write_text(DECLARED, encoding="utf-8")
    return tmp_path


def _recorder() -> tuple[list[tuple[str, str]], repo_variable.Setter]:
    calls: list[tuple[str, str]] = []

    def setter(name: str, value: str) -> int:
        calls.append((name, value))
        return 0

    return calls, setter


def test_a_declared_variable_is_set_through_gh(tmp_path: Path) -> None:
    """A declared name with a value reaches gh variable set exactly once."""
    calls, setter = _recorder()
    code = repo_variable.main(["RELEASER_LOGIN", "releaser"], root=_root(tmp_path), setter=setter)
    assert code == 0
    assert calls == [("RELEASER_LOGIN", "releaser")]


def test_an_undeclared_variable_is_refused_by_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A name contracts/repo-variables.toml does not declare never reaches gh, and is named."""
    calls, setter = _recorder()
    code = repo_variable.main(["DEPLOY_LOGIN", "releaser"], root=_root(tmp_path), setter=setter)
    assert code != 0
    assert calls == []
    assert "DEPLOY_LOGIN is not declared" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("name", "value", "said"),
    [
        ("GITHUB_ACTOR", "releaser", "GitHub reserves"),
        ("RELEASER_LOGIN", "  ", "empty value"),
    ],
    ids=["reserved-prefix", "empty-value"],
)
def test_a_reserved_or_empty_variable_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, value: str, said: str
) -> None:
    """A GITHUB_ name, even declared, or an empty value never reaches gh."""
    calls, setter = _recorder()
    code = repo_variable.main([name, value], root=_root(tmp_path), setter=setter)
    assert code != 0
    assert calls == []
    assert said in capsys.readouterr().out
