# tests/test_deps_lock.py
"""deps:lock re-resolves uv.lock and moves no locked version (D.529).

A pyproject.toml change that names no new version can still change uv.lock: a [build-system]
turns the project's own entry from virtual to editable. deps:add refuses any change to a locked
package and deps:upgrade needs one named, so neither re-locks it. uv lock alone keeps every pin
it can but promises nothing, so the lock is judged before and after: every locked package keeps
its version, none joins or leaves, and a refusal or a failed uv restores both files.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

Uv = Callable[[Sequence[str], Path], int]

BEFORE = {"certifi": "2026.10.23", "requests": "2.34.2", "urllib3": "2.8.0"}
PYPROJECT = '[project]\nname = "demo"\nversion = "0.1.0"\n'


def _lock(versions: dict[str, str], source: str = "virtual") -> str:
    """A lock holding the project itself, by its source kind, beside the given packages."""
    project = f'\n[[package]]\nname = "demo"\nversion = "0.1.0"\nsource = {{ {source} = "." }}\n'
    entries = "".join(
        f'\n[[package]]\nname = "{name}"\nversion = "{version}"\n'
        for name, version in sorted(versions.items())
    )
    return f"version = 1\n{project}{entries}"


def _project(root: Path) -> tuple[bytes, bytes]:
    """A project locked at BEFORE; returns both files' bytes, to prove a restore."""
    (root / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (root / "uv.lock").write_text(_lock(BEFORE), encoding="utf-8")
    return (root / "pyproject.toml").read_bytes(), (root / "uv.lock").read_bytes()


def _files(root: Path) -> tuple[bytes, bytes]:
    return (root / "pyproject.toml").read_bytes(), (root / "uv.lock").read_bytes()


def _uv(after: str, calls: list[tuple[str, ...]], code: int = 0) -> Uv:
    """uv rewriting the lock as a re-lock would, then exiting with code; --check passes."""

    def run(args: Sequence[str], root: Path) -> int:
        calls.append(tuple(args))
        if "--check" in args:
            return 0
        (root / "uv.lock").write_text(after, encoding="utf-8")
        return code

    return run


def test_a_stale_lock_is_re_resolved_keeping_every_version(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from deps_lock import main

    _project(tmp_path)
    calls: list[tuple[str, ...]] = []
    relocked = _lock(BEFORE, "editable")
    code = main([], root=tmp_path, uv=_uv(relocked, calls))
    outcome = json.loads(capsys.readouterr().out)
    assert code == 0, outcome
    assert outcome["code"] == "deps_locked", outcome
    assert (tmp_path / "uv.lock").read_text(encoding="utf-8") == relocked
    assert calls[0] == ("uv", "lock"), calls


def test_a_changed_version_is_refused_and_both_files_restored(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from deps_lock import main

    original = _project(tmp_path)
    moved = _lock({**BEFORE, "requests": "2.35.0"}, "editable")
    code = main([], root=tmp_path, uv=_uv(moved, []))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert "[ERR_DEPS_LOCK_VERSION_CHANGED]" in outcome["message"], outcome
    assert "requests" in outcome["message"], outcome
    assert _files(tmp_path) == original


def test_an_added_or_removed_package_is_refused_and_restored(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from deps_lock import main

    original = _project(tmp_path)
    kept = {name: version for name, version in BEFORE.items() if name != "urllib3"}
    moved = _lock({**kept, "idna": "3.19"}, "editable")
    code = main([], root=tmp_path, uv=_uv(moved, []))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert "[ERR_DEPS_LOCK_MEMBERSHIP_CHANGED]" in outcome["message"], outcome
    assert "idna" in outcome["message"], outcome
    assert "urllib3" in outcome["message"], outcome
    assert _files(tmp_path) == original


def test_a_failed_uv_halts_and_restores(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from deps_lock import main

    original = _project(tmp_path)
    code = main([], root=tmp_path, uv=_uv(_lock(BEFORE, "editable"), [], code=1))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert outcome["code"] == "deps_lock_failed", outcome
    assert _files(tmp_path) == original
