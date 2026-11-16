# tests/test_gitenv.py
"""gitenv.scrubbed_env scrubs a caller's base environment too (D.296, from cs1090a-recsys A.214).

A caller that has already cleaned an environment for another reason passes it as base, and
git's routing variables are still removed by the one module that owns what a git child process
inherits. The hub's index (D.241) still names a temporary index file beside it.
"""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

import gitenv


def test_a_base_environment_is_scrubbed_of_routing_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The base comes back without GIT_DIR and GIT_WORK_TREE; its other keys and itself stay."""
    assert "base" in inspect.signature(gitenv.scrubbed_env).parameters, "no base keyword"
    monkeypatch.setenv("GIT_DIR", "/ambient/.git")
    base = {"GIT_DIR": "/somewhere/.git", "GIT_WORK_TREE": "/somewhere", "KEEP": "1"}
    scrubbed = gitenv.scrubbed_env(base=base)
    assert scrubbed.get("KEEP") == "1", scrubbed
    assert "GIT_DIR" not in scrubbed, scrubbed
    assert "GIT_WORK_TREE" not in scrubbed, scrubbed
    assert base["GIT_DIR"] == "/somewhere/.git", "the base itself was changed"


def test_an_index_is_still_named_beside_a_base(tmp_path: Path) -> None:
    """index sets GIT_INDEX_FILE after the scrub, whatever the base carried."""
    assert "base" in inspect.signature(gitenv.scrubbed_env).parameters, "no base keyword"
    index = tmp_path / "one.index"
    scrubbed = gitenv.scrubbed_env(index, base={"GIT_INDEX_FILE": "/other.index"})
    assert scrubbed.get("GIT_INDEX_FILE") == str(index), scrubbed
