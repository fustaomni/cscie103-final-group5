# tests/test_gov_002_rel.py
"""GOV-002 is verified for release (F.75): a release without its verdict is refused.

THE RELEASE CHECK ITSELF IS DRIVEN: each proof calls its entry point on a fixture tree holding a
release:verify record, judges the range with the committed runs.test_weakening, and reads its
exit code, its announced reason and the verdict it leaves.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

import weakening_rel as rel
from release_verdict import VERDICTS
from release_verify import RECORDS, VerifyEvidence, VerifyRecord
from weakening import POLICY_DIR, RangeWeakening, Weakening

TAG = "v1.0.0"
COMMIT = "0" * 40
POLICY = Path(__file__).resolve().parent.parent / POLICY_DIR
REMOVED = "tests/test_x.py::test_removed"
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


def _range(*found: Weakening) -> RangeWeakening:
    """The range a tag carries since main, holding the given weakenings and no exceptions."""
    return RangeWeakening(
        base=COMMIT,
        head=TAG,
        today=date(2026, 12, 2),
        policy_ref=COMMIT,
        found=found,
        exceptions=(),
    )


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


def test_a_release_without_the_gov_002_verdict_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.75: a release whose range removes a proof undeclared is refused, nothing recorded."""
    root = _tree(tmp_path, True)
    removed = Weakening(kind="removed_proof", target=REMOVED)
    monkeypatch.setattr(rel, "observe", lambda _root, _tag: _range(removed))
    assert rel.main(TAG, root=root, policy=POLICY) != 0
    captured = capsys.readouterr()
    assert f"removed_proof {REMOVED} weakens the tests" in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()


def test_a_release_holding_gov_002_records_its_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.75: a verified release whose range weakens nothing records all four parts."""
    root = _tree(tmp_path, True)
    monkeypatch.setattr(rel, "observe", lambda _root, _tag: _range())
    assert rel.main(TAG, root=root, policy=POLICY) == 0, capsys.readouterr().out
    kept = root / VERDICTS / TAG / "GOV-002-REL.json"
    recorded = json.loads(kept.read_text(encoding="utf-8"))
    assert recorded["contract_id"] == "test-weakening/v1", recorded
    assert recorded["policy"] == "runs.test_weakening", recorded
    assert recorded["enforcement_point"] == "test-weakening:gate", recorded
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
    """F.75: a release whose record is absent, unverified or unreadable is refused."""
    root = _tree(tmp_path, record)
    monkeypatch.setattr(rel, "observe", lambda _root, _tag: _range())
    assert rel.main(TAG, root=root, policy=POLICY) != 0
    captured = capsys.readouterr()
    assert "weakening_unverified" in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()
