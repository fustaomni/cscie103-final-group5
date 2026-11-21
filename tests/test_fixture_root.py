# tests/test_fixture_root.py
"""The resolved-bundle fixture writes the bundle root as <ROOT> (D.532).

A bundle with a wheel artifact resolves its path and its files to the absolute checkout path, so
a fixture captured in one checkout failed in the gate's snapshot, whose root is a temp directory.
Snapshot practice is to replace the root's prefix with a placeholder before writing: the same
bundle then serializes identically from any root, and a path outside the root is kept as it is.
"""

from __future__ import annotations

import json

from pydantic import JsonValue

import update_fixtures

INSIDE = "/Users/someone/project"
SNAPSHOT = "/private/tmp/snapshot-gate-x/snapshot"
WORKSPACE = "/Workspace/.bundle-fixture-never-deployed/project"


def _resolved(root: str) -> dict[str, JsonValue]:
    """The artifact block the CLI resolves for a whl built at the bundle root."""
    pipeline: dict[str, JsonValue] = {
        "files": [{"source": f"{root}/dist/*.whl"}],
        "path": root,
        "type": "whl",
    }
    return {"artifacts": {"pipeline": pipeline}, "workspace": {"root_path": WORKSPACE}}


def _written(root: str, document: dict[str, JsonValue]) -> str:
    assert hasattr(update_fixtures, "relocate"), "update_fixtures.relocate"
    relocated = update_fixtures.relocate(document, root)
    return json.dumps(relocated, indent=2, sort_keys=True)


def test_a_capture_from_another_checkout_serializes_to_the_same_fixture() -> None:
    """The worktree and the gate's snapshot write the same bytes, the root as <ROOT>."""
    here = _written(INSIDE, _resolved(INSIDE))
    there = _written(SNAPSHOT, _resolved(SNAPSHOT))
    assert here == there, (here, there)
    assert '"path": "<ROOT>"' in here, here
    assert '"source": "<ROOT>/dist/*.whl"' in here, here
    assert INSIDE not in here, here


def test_a_path_outside_the_bundle_root_is_kept_as_it_is() -> None:
    """A sibling sharing the root's prefix, and a workspace path, are not the bundle root."""
    sibling = f"{INSIDE}-other/dist/x.whl"
    document: dict[str, JsonValue] = {"files": [sibling], "root_path": WORKSPACE}
    written = _written(INSIDE, document)
    assert sibling in written, written
    assert WORKSPACE in written, written
