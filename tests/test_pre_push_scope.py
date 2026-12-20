# tests/test_pre_push_scope.py
"""A push that only retires branches skips the offline gate; anything else runs it (F.222)."""

from __future__ import annotations

from pathlib import Path

import pre_push_gate
import pre_push_scope
from pre_push_scope import PushScope
from push_lineage import Ancestry, PushUpdates, RefUpdate

TREE = "a" * 40
ZERO = "0" * 40
SHA = "b" * 40


def _update(local_ref: str, remote_ref: str, ancestry: Ancestry) -> RefUpdate:
    local = ZERO if ancestry == "delete" else SHA
    remote = ZERO if ancestry == "new" else SHA
    return RefUpdate(
        local_ref=local_ref,
        local_sha=local,
        remote_ref=remote_ref,
        remote_sha=remote,
        ancestry=ancestry,
    )


ARCHIVE = _update("refs/tags/archive/feature/old", "refs/tags/archive/feature/old", "new")
DELETE = _update("(delete)", "refs/heads/feature/old", "delete")
MOVED = _update("refs/heads/feature/new", "refs/heads/feature/new", "contained")
UNREADABLE = RefUpdate(
    local_ref="garbled", local_sha="", remote_ref="", remote_sha="", ancestry="unknown"
)


def _gated(tmp_path: Path, scope: PushScope) -> list[str]:
    """Which gates the hook ran for this push: none when it only retired branches."""
    ran: list[str] = []

    def gate() -> int:
        ran.append("gate")
        return 0

    code = pre_push_gate.main(
        [],
        ledger=tmp_path / "ledger.jsonl",
        observe=lambda: (TREE, False),
        run=gate,
        scope=lambda: scope,
    )
    assert code == 0, code
    return ran


def test_an_archive_tag_only_push_skips_the_offline_gate(tmp_path: Path) -> None:
    """F.222: creating refs/tags/archive/* alone is a retirement, so nothing is gated."""
    assert _gated(tmp_path, PushScope(read=True, updates=(ARCHIVE,))) == []


def test_a_feature_branch_delete_skips_the_offline_gate(tmp_path: Path) -> None:
    """F.222: an archive tag and the feature branch it retires are pushed ungated."""
    assert _gated(tmp_path, PushScope(read=True, updates=(ARCHIVE, DELETE))) == []


def test_a_branch_update_beside_an_archive_tag_runs_the_offline_gate(tmp_path: Path) -> None:
    """F.222: one branch moved to a new commit makes the whole push a code push."""
    assert _gated(tmp_path, PushScope(read=True, updates=(ARCHIVE, MOVED))) == ["gate"]


def test_unreadable_ref_lines_run_the_offline_gate(tmp_path: Path) -> None:
    """F.222: a line the hook could not read, or no record at all, runs the full gate."""
    assert _gated(tmp_path, PushScope(read=True, updates=(UNREADABLE,))) == ["gate"]
    assert _gated(tmp_path, PushScope(read=False)) == ["gate"]


def test_the_hook_record_is_read_once_then_consumed(tmp_path: Path) -> None:
    """F.222: hook:gate reads what hook:fast-forward left, and a second read finds nothing."""
    record = tmp_path / "updates.json"
    record.write_text(PushUpdates(updates=(ARCHIVE,)).model_dump_json(), encoding="utf-8")
    assert pre_push_scope.observe(record) == PushScope(read=True, updates=(ARCHIVE,))
    assert pre_push_scope.observe(record) == PushScope(read=False)
