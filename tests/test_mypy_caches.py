"""Each platform's type check keeps its own mypy cache (D.286).

mypy validates a cached module against the options that wrote it, platform included, so a
darwin run and a linux run sharing one cache evict each other and both always run cold. Each
type-check gate therefore names its own cache directory.
"""

from __future__ import annotations

from check_all import GATES


def _cache_dir(name: str) -> str | None:
    command = next(list(spec.command) for spec in GATES if spec.name == name)
    if "--cache-dir" not in command:
        return None
    return command[command.index("--cache-dir") + 1]


def test_each_platform_keeps_its_own_mypy_cache() -> None:
    """Both type-check gates name a cache directory, and not the same one."""
    darwin = _cache_dir("types (darwin)")
    linux = _cache_dir("types (linux)")
    assert darwin is not None and linux is not None, (darwin, linux)
    assert darwin != linux, darwin
