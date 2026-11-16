# tests/test_bootstrap_toolchain.py
"""The pinned toolchain arrives on a machine without Nix, verified by digest (D.348).

PORTED FROM cs1090a-recsys's bootstrap_toolchain (RS.2). A FAS OnDemand session once installed
gh and mise from commands typed into a chat; this holds those steps once, checked. It runs before
uv or mise exist, so it uses the standard library only. Every tool gets a plan first, nothing is
downloaded without --yes, a tool already at its pinned version is left alone, and a digest
mismatch installs nothing and names both values: on the day upstream wrote this, that gate
refused a placeholder digest and a misread checksums file.

ADAPTED. The hub's FAS mode (D.289) already has mise install the flake's nine tools; what it
lacked is mise itself and gh, which these pin. Downloads are scripted here, never real.
"""

from __future__ import annotations

import ast
import hashlib
import io
import json
import re
import sys
import tarfile
from pathlib import Path

import pytest

import toolchain_prelude
from command_outcome import CommandOutcome

ROOT = Path(__file__).resolve().parent.parent
LINUX = ("Linux", "x86_64")
URL = "https://example.invalid/probe-1.0.0.tar.gz"
DIGEST = re.compile(r"^[0-9a-f]{64}$")


def _archive() -> bytes:
    """A tar.gz holding probe/bin/probe, a script that reports version 1.0.0."""
    script = b"#!/bin/sh\necho '1.0.0 (probe)'\n"
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        member = tarfile.TarInfo("probe/bin/probe")
        member.size = len(script)
        member.mode = 0o755
        archive.addfile(member, io.BytesIO(script))
    return buffer.getvalue()


def _declare(tmp_path: Path, digest: str) -> Path:
    declared = {
        "contract": "bootstrap-toolchain/v1",
        "tools": {
            "probe": {
                "version": "1.0.0",
                "artifacts": {
                    "x86_64-linux": {
                        "url": URL,
                        "sha256": digest,
                        "dir": "probe",
                        "kind": "archive",
                    }
                },
                "binaries": ["bin/probe"],
                "probe": {"args": ["--version"], "pattern": "^{version} "},
            }
        },
    }
    path = tmp_path / "bootstrap-toolchain.json"
    path.write_text(json.dumps(declared), encoding="utf-8")
    return path


class _Network:
    """Serves the archive and records every URL asked for."""

    def __init__(self, body: bytes) -> None:
        self.body = body
        self.asked: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.asked.append(url)
        return self.body


def _run(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    *argv: str,
    digest: str,
    network: _Network,
    system: tuple[str, str] = LINUX,
    installed: str | None = None,
) -> tuple[int, CommandOutcome]:
    code = toolchain_prelude.main(
        list(argv),
        declaration=_declare(tmp_path, digest),
        destination=tmp_path / "bin",
        system=system,
        fetch=network,
        probe=lambda _path, _args: installed,
    )
    return code, CommandOutcome.model_validate_json(capsys.readouterr().out)


def test_a_digest_mismatch_installs_nothing_and_names_both_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A wrong digest is refused before anything is extracted, saying what was expected."""
    body = _archive()
    wrong = "0" * 64
    code, outcome = _run(tmp_path, capsys, "--yes", digest=wrong, network=_Network(body))
    assert code == 2, outcome
    assert "ERR_BOOTSTRAP_DIGEST_MISMATCH" in outcome.message, outcome
    assert wrong in outcome.message, outcome
    assert hashlib.sha256(body).hexdigest() in outcome.message, outcome
    assert not (tmp_path / "bin" / "probe").exists()


def test_a_tool_already_at_its_pinned_version_is_left_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A second copy of a correct tool is the drift this removes."""
    body = _archive()
    network = _Network(body)
    digest = hashlib.sha256(body).hexdigest()
    code, outcome = _run(
        tmp_path, capsys, "--yes", digest=digest, network=network, installed="1.0.0 (system)"
    )
    assert code == 0, outcome
    assert network.asked == [], network.asked


def test_an_unsupported_platform_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A platform with no declared artifact is named, never guessed."""
    body = _archive()
    digest = hashlib.sha256(body).hexdigest()
    code, outcome = _run(
        tmp_path, capsys, digest=digest, network=_Network(body), system=("Windows", "AMD64")
    )
    assert code == 2, outcome
    assert "ERR_BOOTSTRAP_UNSUPPORTED_PLATFORM" in outcome.message, outcome


def test_without_yes_it_plans_and_downloads_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """What will happen is said before anything is downloaded."""
    body = _archive()
    network = _Network(body)
    digest = hashlib.sha256(body).hexdigest()
    code, outcome = _run(tmp_path, capsys, digest=digest, network=network)
    assert code == 0, outcome
    assert outcome.code == "planned", outcome
    assert network.asked == [], network.asked
    assert "install" in json.dumps(outcome.data), outcome


def test_a_verified_archive_installs_its_binaries(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Verified, then extracted, then each binary installed under its own name."""
    body = _archive()
    digest = hashlib.sha256(body).hexdigest()
    code, outcome = _run(tmp_path, capsys, "--yes", digest=digest, network=_Network(body))
    assert code == 0, outcome
    installed = tmp_path / "bin" / "probe"
    assert installed.is_file(), outcome
    assert installed.stat().st_mode & 0o111, oct(installed.stat().st_mode)


def test_the_declaration_pins_every_artifact_by_a_full_digest() -> None:
    """The hub's own pins: mise and gh, both platforms, official releases, full digests."""
    declared = json.loads((ROOT / "contracts" / "bootstrap-toolchain.json").read_text("utf-8"))
    tools = declared["tools"]
    assert sorted(tools) == ["gh", "mise"], sorted(tools)
    artifacts = [art for tool in tools.values() for art in tool["artifacts"].values()]
    assert len(artifacts) == 4, artifacts
    assert [a["url"] for a in artifacts if not a["url"].startswith("https://github.com/")] == []
    assert [a["sha256"] for a in artifacts if not DIGEST.match(a["sha256"])] == []


def test_it_imports_only_the_standard_library() -> None:
    """It runs before uv or mise exist, so nothing it imports may need installing."""
    tree = ast.parse((ROOT / "bootstrap" / "toolchain_prelude.py").read_text("utf-8"))
    names = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    names |= {
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }
    assert names, names
    assert sorted(names - sys.stdlib_module_names - {"__future__"}) == [], names
