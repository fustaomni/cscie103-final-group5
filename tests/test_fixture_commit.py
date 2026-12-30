# tests/test_fixture_commit.py
"""E.35: the commit the CLI resolves is pinned in the fixture, wherever it was substituted.

The daily job's git_commit parameter defaults to ${bundle.git.commit}, so the resolved bundle
carries the SHA outside bundle.git. Captured as-is, the fixture would go stale on every
commit, and fixtures:update would be run without its diff being read.
"""

import json

from pydantic import JsonValue

import update_fixtures

SHA = "0123456789abcdef0123456789abcdef01234567"


def _bundle() -> dict[str, JsonValue]:
    return {
        "bundle": {"git": {"commit": SHA, "branch": "feature/model-run-logged"}},
        "resources": {
            "jobs": {"daily": {"parameters": [{"name": "git_commit", "default": SHA}]}},
        },
    }


def test_the_resolved_commit_is_pinned_wherever_it_was_substituted() -> None:
    pinned = update_fixtures.pin_commit(_bundle())
    assert SHA not in json.dumps(pinned)
    assert update_fixtures.COMMIT_PLACEHOLDER in json.dumps(pinned["resources"])


def test_the_normalized_fixture_holds_no_commit() -> None:
    normalized = update_fixtures.normalized(_bundle(), "/nowhere")
    assert SHA not in json.dumps(normalized)
