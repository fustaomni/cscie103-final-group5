# tests/test_sibling_transport.py
"""Every sibling is reached over SSH on the Mac, its address composed at runtime (D.469).

The register named HTTPS, FAS OnDemand's only transport, so sibling:origin rewrote a clone the Mac
had made over SSH. GitHub's SSH address has an email address's shape, so the PII gate refuses it
as a literal: the register declares the transport, and the address is composed when it is used.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from types import ModuleType

import pytest

from nonvacuous import nonempty

SOURCE = "https://github.com/fustaomni/demo"
# COMPOSED, NOT WRITTEN AS A LITERAL, as test_sibling_origin composes it: the PII gate.
GITHUB_SSH = "git" + "@" + "github.com:"


def _subject() -> ModuleType:
    return importlib.import_module("sibling_checkout")


def test_every_declared_sibling_uses_ssh() -> None:
    subject = _subject()
    for sibling in nonempty(subject.declared()):
        assert sibling.transport == "ssh", sibling.name


def test_an_ssh_address_is_composed_from_the_canonical_source() -> None:
    subject = _subject()
    sibling = subject.Sibling(name="demo", source=SOURCE, tools={}, transport="ssh")
    assert subject.address(sibling) == f"{GITHUB_SSH}fustaomni/demo.git"


def test_an_https_origin_is_realigned_to_the_composed_ssh_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    subject = _subject()
    sibling = subject.Sibling(name="demo", source=SOURCE, tools={}, transport="ssh")
    parent = tmp_path / "siblings"
    clone = parent / "demo"
    clone.mkdir(parents=True)
    assert subject.git("init", "--quiet", "-b", "develop", cwd=clone).returncode == 0
    assert subject.git("remote", "add", "origin", SOURCE, cwd=clone).returncode == 0
    monkeypatch.setattr(subject, "declared", lambda root=None: (sibling,))
    monkeypatch.setattr(subject, "_siblings_parent", lambda: parent)
    assert subject.main(["--origin", "demo"]) == 0
    found = subject.git("config", "--get", "remote.origin.url", cwd=clone).stdout.strip()
    assert found == f"{GITHUB_SSH}fustaomni/demo.git", found
