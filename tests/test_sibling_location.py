# tests/test_sibling_location.py
"""A sibling's location is declared once, in contracts/siblings.toml (D.466).

The survey read each sibling where siblings.toml declares it, while every sibling task derived it
as the main checkout's parent plus the name; the two agreed only by folder layout and could not
place cs1090a-recsys under ~/code/fustaomni on the Mac.
"""

from __future__ import annotations

import importlib
import os
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import cast

import pytest

from nonvacuous import nonempty

SOURCE = "https://github.com/fustaomni/demo"


def _subject() -> ModuleType:
    return importlib.import_module("sibling_checkout")


def _located(subject: ModuleType) -> Callable[..., Path]:
    found = getattr(subject, "located", None)
    assert callable(found), "sibling_checkout has no located()"
    return cast(Callable[..., Path], found)


def _hub(tmp_path: Path, line: str) -> Path:
    hub = tmp_path / "hub"
    (hub / "contracts").mkdir(parents=True)
    (hub / "contracts" / "siblings.toml").write_text(f"[siblings]\n{line}\n", encoding="utf-8")
    return hub


def test_a_sibling_is_judged_where_siblings_toml_declares_it(tmp_path: Path) -> None:
    subject = _subject()
    sibling = subject.Sibling(name="demo", source=SOURCE, tools={})
    declared = tmp_path / "elsewhere" / "demo"
    hub = _hub(tmp_path, f'demo = "{declared}"')
    found = _located(subject)(sibling, tmp_path / "parent", hub)
    assert found == declared, found


def test_a_home_relative_path_resolves_under_the_home_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    subject = _subject()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    sibling = subject.Sibling(name="demo", source=SOURCE, tools={})
    hub = _hub(tmp_path, 'demo = "~/code/fustaomni/demo"')
    found = _located(subject)(sibling, tmp_path / "parent", hub)
    assert found == tmp_path / "home" / "code" / "fustaomni" / "demo", found


def test_a_relative_path_resolves_from_the_checkouts_root(tmp_path: Path) -> None:
    subject = _subject()
    sibling = subject.Sibling(name="demo", source=SOURCE, tools={})
    hub = _hub(tmp_path, 'demo = "../demo"')
    survey = importlib.import_module("centralization_survey")
    found = _located(subject)(sibling, tmp_path / "parent", hub)
    assert found == (survey.home(hub) / "../demo").resolve(), found


def test_the_survey_and_the_sibling_tasks_resolve_one_location(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout = _subject()
    survey = importlib.import_module("centralization_survey")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    hub = _hub(tmp_path, 'near = "../near"' + os.linesep + 'far = "~/code/fustaomni/far"')
    text = (hub / "contracts" / "siblings.toml").read_text(encoding="utf-8")
    surveyed = getattr(survey, "locations", None)
    assert callable(surveyed), "centralization_survey has no locations()"
    places = surveyed(text, hub)
    # EVERY SIBLING HERE IS DECLARED, so the fallback parent is never read.
    parent = Path("/no-sibling-parent")
    for name in nonempty(sorted(places)):
        sibling = checkout.Sibling(name=name, source=SOURCE, tools={})
        assert _located(checkout)(sibling, parent, hub).resolve() == places[name], name


def test_a_project_without_the_register_keeps_the_derived_location(tmp_path: Path) -> None:
    subject = _subject()
    sibling = subject.Sibling(name="demo", source=SOURCE, tools={})
    bare = tmp_path / "bare"
    bare.mkdir()
    found = _located(subject)(sibling, tmp_path / "parent", bare)
    assert found == tmp_path / "parent" / "demo", found
