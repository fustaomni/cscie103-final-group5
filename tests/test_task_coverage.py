# tests/test_task_coverage.py
"""A tool arrives only through tools:install, recorded like every other operation (D.293).

Ported from cs1090a-recsys A.26 and A.103. On the laptop and in CI the tools come from the Nix
flake, and mise.toml pins none (mise.toml:41). Only the FAS OnDemand mode pins tools through mise,
so there mise's auto_install, on by default, would install a missing one silently the moment a
task runs. It is off in that mode, and tools:install installs exactly what the mode pins.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
PLATFORM = "linux-x64"
INSTALL = "MISE_ENV=ood mise install --locked"
LOCK = f"MISE_ENV=ood mise lock --platform {PLATFORM}"


def _load(name: str) -> dict[str, object]:
    return tomllib.loads((ROOT / name).read_text(encoding="utf-8"))


def test_a_tool_arrives_only_through_tools_install() -> None:
    base = _load("mise.toml")
    assert "tools" not in base, "the laptop's tools come from the flake, never from mise"
    settings = _load("mise.ood.toml").get("settings")
    assert isinstance(settings, dict) and settings.get("auto_install") is False, settings
    tasks = base["tasks"]
    assert isinstance(tasks, dict), tasks
    body = tasks.get("tools:install")
    assert isinstance(body, dict) and body.get("run") == INSTALL, body


def test_the_fas_mode_locks_its_tools_for_its_platform() -> None:
    """D.426: tools:lock writes mise.ood.lock, every FAS pin at its version, for linux-x64 only."""
    tasks = _load("mise.toml")["tasks"]
    assert isinstance(tasks, dict), tasks
    body = tasks.get("tools:lock")
    assert isinstance(body, dict) and body.get("run") == LOCK, body
    pinned = _load("mise.ood.toml")["tools"]
    locked = _load("mise.ood.lock")["tools"]
    assert isinstance(pinned, dict) and isinstance(locked, dict), (pinned, locked)
    assert sorted(locked) == sorted(pinned), (sorted(locked), sorted(pinned))
    for name, entries in nonempty(locked.items()):
        assert isinstance(entries, list) and entries, (name, entries)
        first = entries[0]
        assert isinstance(first, dict), (name, first)
        assert first.get("version") == pinned[name], (name, first.get("version"), pinned[name])
        platforms = {
            key.removeprefix("platforms.") for key in first if key.startswith("platforms.")
        }
        assert platforms == {PLATFORM}, (name, platforms)
