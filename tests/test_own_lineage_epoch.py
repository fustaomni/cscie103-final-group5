# tests/test_own_lineage_epoch.py
"""F.277: a push is judged against this repository's own lineage epoch, never the hub's.

contracts/lineage.toml names a commit this repository holds, so hook:lineage holds on every
current checkout; and a remote delete the pre-push job refused is reported with that job's
verdict beside git's own error, so branches:prune names why it was refused.
"""

from __future__ import annotations

import tomllib

import branches_prune
import clone_lineage

HUB_EPOCH = "936d5fc97a258cc3a13231d4f9742873962b8932"
PUSH_ERROR = "error: failed to push some refs to 'origin'"
HOOK_VERDICT = "[ERR_CLONE_LINEAGE_NOT_HELD] HEAD does not descend from lineage epoch"


def test_the_declared_epoch_is_not_the_hub_epoch() -> None:
    """Read from contracts/lineage.toml alone, so it holds in a copy of the tree with no history."""
    declared = clone_lineage.Lineage.model_validate(
        tomllib.loads(clone_lineage.LINEAGE.read_text(encoding="utf-8"))
    )
    assert declared.epoch != HUB_EPOCH, declared


def test_the_declared_epoch_is_a_commit_this_repository_holds() -> None:
    """Judged by git in this checkout: the gate runs it where the repository's history is."""
    checked = clone_lineage.observe(clone_lineage.ROOT, clone_lineage.LINEAGE)
    assert checked.epoch != HUB_EPOCH, checked
    assert checked.head == "held", checked


def test_a_refused_remote_delete_names_the_hook_verdict() -> None:
    said = branches_prune.refusal(1, HOOK_VERDICT, PUSH_ERROR)
    assert PUSH_ERROR in said, said
    assert HOOK_VERDICT in said, said
    assert branches_prune.refusal(1, "", "") == "git exited 1 with no message"
