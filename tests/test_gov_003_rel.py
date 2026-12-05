# tests/test_gov_003_rel.py
"""GOV-003 is verified for release (F.76): a release without its verdict is refused.

THE RELEASE CHECK ITSELF IS DRIVEN: each proof calls its entry point on a fixture tree holding a
release:verify record, and reads its exit code, its announced reason and the verdict it leaves.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import definition_of_done_rel as rel
from definition_of_done import DefinitionOfDone, EvidencedEntry, OwnedStep
from release_verdict import VERDICTS
from release_verify import RECORDS, VerifyEvidence, VerifyRecord

TAG = "v1.0.0"
COMMIT = "0" * 40
PROOF = '{"kind": "proof", "test": "tests/test_gov_003_rel.py::test_a_breach"}'
EVIDENCE = VerifyEvidence(
    job="daily_job",
    tag=TAG,
    resolved=True,
    commit=COMMIT,
    ran=True,
    failed_step="",
    detail="",
    run_id=1,
    result_state="SUCCESS",
    notebook_views=1,
    export_bytes=2048,
    minimum_bytes=1024,
)


def _plan(backup: str) -> DefinitionOfDone:
    """A done step owned by the platform role, with the given backup."""
    step = OwnedStep(
        id="F.76",
        owner="data-engineer-platform",
        backup=backup,
        done=True,
        entries=(EvidencedEntry(entry=PROOF, evidenced=True),),
    )
    return DefinitionOfDone(roles=("data-engineer-platform", "data-architect"), steps=(step,))


def _tree(root: Path, record: bool | str | None) -> Path:
    """A tree whose release record is verified (True), unverified (False), raw text or absent."""
    target = root / RECORDS / f"{TAG}.json"
    target.parent.mkdir(parents=True)
    if isinstance(record, bool):
        document = VerifyRecord(verified=record, evidence=EVIDENCE).model_dump_json()
        target.write_text(document, encoding="utf-8")
    elif record is not None:
        target.write_text(record, encoding="utf-8")
    return root


def test_a_release_without_the_gov_003_verdict_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.76: a release whose plan breaks GOV-003 is refused, and no verdict is recorded."""
    root = _tree(tmp_path, True)
    monkeypatch.setattr(rel, "observe", lambda _root: _plan("data-engineer-platform"))
    assert rel.main(TAG, root=root) != 0
    captured = capsys.readouterr()
    assert "as its own backup" in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()


def test_a_release_holding_gov_003_records_its_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.76: a verified release whose plan holds GOV-003 records a verdict naming four parts."""
    root = _tree(tmp_path, True)
    monkeypatch.setattr(rel, "observe", lambda _root: _plan("data-architect"))
    assert rel.main(TAG, root=root) == 0, capsys.readouterr().out
    kept = root / VERDICTS / TAG / "GOV-003-REL.json"
    recorded = json.loads(kept.read_text(encoding="utf-8"))
    assert recorded["contract_id"] == "definition-of-done/v1", recorded
    assert recorded["policy"] == "runs.definition_of_done", recorded
    assert recorded["enforcement_point"] == "definition of done", recorded
    assert recorded["commit"] == COMMIT, recorded


@pytest.mark.parametrize(
    "record",
    [
        pytest.param(None, id="absent"),
        pytest.param(False, id="unverified"),
        pytest.param("{", id="not-json"),
    ],
)
def test_a_release_with_no_verified_record_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    record: bool | str | None,
) -> None:
    """F.76: a release whose record is absent, unverified or unreadable is refused."""
    root = _tree(tmp_path, record)
    monkeypatch.setattr(rel, "observe", lambda _root: _plan("data-architect"))
    assert rel.main(TAG, root=root) != 0
    captured = capsys.readouterr()
    assert "done_release_unobserved" in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()
