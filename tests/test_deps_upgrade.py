# tests/test_deps_upgrade.py
"""deps:upgrade raises named locked packages and changes nothing else in uv.lock (D.359).

check:deps' first live run (D.356) found certifi, filelock, setuptools and urllib3 vulnerable,
and no governed task could upgrade a locked package: deps:add refuses any locked version change.
uv lock --upgrade-package raises one package within its constraints, but it does not promise
that only that entry changes, so the lock is judged before and after: every named package must
rise, nothing unnamed may change or vanish, and a refusal or a failed uv restores both files.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

Uv = Callable[[Sequence[str], Path], int]

BEFORE = {"certifi": "2026.7.22", "requests": "2.34.2", "urllib3": "2.7.0"}
PYPROJECT = '[project]\nname = "demo"\nversion = "0.1.0"\n'


def _lock(versions: dict[str, str]) -> str:
    entries = "".join(
        f'\n[[package]]\nname = "{name}"\nversion = "{version}"\n'
        for name, version in sorted(versions.items())
    )
    return f"version = 1\n{entries}"


def _project(root: Path) -> bytes:
    """A project locked at BEFORE; returns the lock's bytes, to prove a restore."""
    (root / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (root / "uv.lock").write_text(_lock(BEFORE), encoding="utf-8")
    return (root / "uv.lock").read_bytes()


def _uv(after: dict[str, str] | None, calls: list[tuple[str, ...]], code: int = 0) -> Uv:
    """uv rewriting the lock as an upgrade would, then exiting with code; --check passes."""

    def run(args: Sequence[str], root: Path) -> int:
        calls.append(tuple(args))
        if "--check" in args:
            return 0
        if after is not None:
            (root / "uv.lock").write_text(_lock(after), encoding="utf-8")
        return code

    return run


def test_named_packages_rise_and_nothing_else_moves(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from deps_upgrade import main

    _project(tmp_path)
    after = {**BEFORE, "certifi": "2026.10.23", "urllib3": "2.8.0"}
    code = main(["certifi", "urllib3"], root=tmp_path, uv=_uv(after, []))
    outcome = json.loads(capsys.readouterr().out)
    assert code == 0, outcome
    assert outcome["code"] == "deps_upgraded", outcome
    assert (tmp_path / "uv.lock").read_text(encoding="utf-8") == _lock(after)


def test_a_named_package_that_did_not_rise_is_refused_and_restored(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from deps_upgrade import main

    original = _project(tmp_path)
    code = main(["certifi"], root=tmp_path, uv=_uv(dict(BEFORE), []))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert "[ERR_DEPS_UPGRADE_NOT_RAISED]" in outcome["message"], outcome
    assert "certifi" in outcome["message"], outcome
    assert (tmp_path / "uv.lock").read_bytes() == original


def test_a_collateral_change_is_refused_and_restored(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from deps_upgrade import main

    original = _project(tmp_path)
    after = {**BEFORE, "certifi": "2026.10.23", "requests": "2.35.0"}
    code = main(["certifi"], root=tmp_path, uv=_uv(after, []))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert "[ERR_DEPS_UPGRADE_COLLATERAL]" in outcome["message"], outcome
    assert "requests" in outcome["message"], outcome
    assert (tmp_path / "uv.lock").read_bytes() == original


def test_an_unlocked_name_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from deps_upgrade import main

    original = _project(tmp_path)
    code = main(["nowhere"], root=tmp_path, uv=_uv(dict(BEFORE), []))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert "[ERR_DEPS_UPGRADE_UNLOCKED]" in outcome["message"], outcome
    assert "nowhere" in outcome["message"], outcome
    assert (tmp_path / "uv.lock").read_bytes() == original


def test_a_failed_uv_halts_and_restores(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from deps_upgrade import main

    original = _project(tmp_path)
    after = {**BEFORE, "certifi": "2026.10.23"}
    code = main(["certifi"], root=tmp_path, uv=_uv(after, [], code=1))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert outcome["code"] == "deps_upgrade_failed", outcome
    assert (tmp_path / "uv.lock").read_bytes() == original


def test_each_named_package_gets_its_own_upgrade_flag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from deps_upgrade import main

    _project(tmp_path)
    calls: list[tuple[str, ...]] = []
    after = {**BEFORE, "certifi": "2026.10.23", "urllib3": "2.8.0"}
    main(["certifi", "urllib3"], root=tmp_path, uv=_uv(after, calls))
    capsys.readouterr()
    assert len(calls) >= 1, calls
    upgrade = ("uv", "lock", "--upgrade-package", "certifi", "--upgrade-package", "urllib3")
    assert calls[0] == upgrade, calls
