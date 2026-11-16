# tests/test_machine_mode.py
"""The machine selects its mise mode in its own miserc, from the checkout's modes (D.434)."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

import machine_mode
from machine_mode import MARKER, select

MODES = ("ood",)


def test_the_machine_selects_its_mode_in_its_own_miserc(tmp_path: Path) -> None:
    miserc = tmp_path / "mise" / "miserc.local.toml"
    selection = select("ood", modes=MODES, miserc=miserc)
    assert selection.written, selection
    text = miserc.read_text(encoding="utf-8")
    assert text.startswith(MARKER), text
    assert tomllib.loads(text)["env"] == ["ood"], text


def test_an_unknown_mode_is_refused(tmp_path: Path) -> None:
    miserc = tmp_path / "miserc.local.toml"
    selection = select("laptop", modes=MODES, miserc=miserc)
    assert not selection.written, selection
    assert not miserc.exists()


def test_a_selection_it_did_not_write_is_refused(tmp_path: Path) -> None:
    miserc = tmp_path / "miserc.local.toml"
    miserc.write_text('env = ["ci"]\\n', encoding="utf-8")
    selection = select("ood", modes=MODES, miserc=miserc)
    assert selection.foreign and not selection.written, selection
    assert miserc.read_text(encoding="utf-8") == 'env = ["ci"]\\n'


def test_an_undeclared_mode_is_refused_on_the_spine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    miserc = tmp_path / "miserc.local.toml"
    monkeypatch.setattr(machine_mode, "MISERC", miserc)
    assert machine_mode.main(["laptop"]) != 0
    assert not miserc.exists()
