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


def _nested(path: tuple[str, ...], leaf: str) -> dict[str, JsonValue]:
    node: JsonValue = leaf
    for key in reversed(path[1:]):
        node = {key: node}
    return {path[0]: node}


def test_normalized_relocates_scrubs_and_redacts() -> None:
    """D.537: one normalizer, the one capture() writes with and the identity proof compares by."""
    assert hasattr(update_fixtures, "normalized"), "update_fixtures.normalized"
    here = update_fixtures.normalized(_resolved(INSIDE), INSIDE)
    there = update_fixtures.normalized(_resolved(SNAPSHOT), SNAPSHOT)
    assert here == there, (here, there)
    assert "<ROOT>" in json.dumps(here), here
    path = tuple(update_fixtures.SCRUBBED_PATHS[0])
    volatile = update_fixtures.normalized(_nested(path, "volatile"), INSIDE)
    assert "volatile" not in json.dumps(volatile), volatile
    address = "@".join(("a.deployer", "example.org"))
    redacted = update_fixtures.normalized({"owner": address}, INSIDE)
    assert address not in json.dumps(redacted), redacted
