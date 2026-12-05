# tests/test_sec_001_rel.py
"""The role and authorization matrix is verified for release (D.47, SEC-001 REL).

THE RELEASE CHECK ITSELF IS DRIVEN: each proof calls its entry point on a fixture tree holding a
release:verify record, judges the matrix this repository declares with the real
runs.authorization_matrix, and reads its exit code, its reason and the verdict it leaves.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import authorization_matrix
import authorization_matrix_rel as rel
from authorization_matrix import Authorization, Grant
from nonvacuous import nonempty
from release_verdict import VERDICTS
from release_verify import RECORDS, VerifyEvidence, VerifyRecord

REPO = Path(__file__).resolve().parent.parent
TAG = "v1.0.0"
COMMIT = "0" * 40
INTRUDER = "account users"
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


def _declared(_root: Path) -> Authorization:
    """The matrix and grants this repository declares, as the release ships them."""
    return authorization_matrix.observe(REPO)


def _intruded(_root: Path) -> Authorization:
    """The declared grants plus one to a principal no role declares."""
    held = authorization_matrix.observe(REPO)
    first = nonempty(held.grants)[0]
    intruder = Grant(object=first.object, principal=INTRUDER, action=first.action)
    return held.model_copy(update={"grants": (*held.grants, intruder)})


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


def test_a_release_without_the_sec_001_verdict_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.47: a release declaring a grant no role holds is refused, naming it; nothing recorded."""
    root = _tree(tmp_path, True)
    monkeypatch.setattr(rel, "observe", _intruded)
    assert rel.main(TAG, root=root) != 0
    captured = capsys.readouterr()
    assert INTRUDER in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()


def test_a_release_holding_sec_001_records_its_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.47: a verified release whose declared grants hold records all four parts."""
    root = _tree(tmp_path, True)
    monkeypatch.setattr(rel, "observe", _declared)
    assert rel.main(TAG, root=root) == 0, capsys.readouterr().out
    kept = root / VERDICTS / TAG / "SEC-001-REL.json"
    recorded = json.loads(kept.read_text(encoding="utf-8"))
    assert recorded["contract_id"] == "authorization-matrix/v1", recorded
    assert recorded["policy"] == "runs.authorization_matrix", recorded
    assert recorded["enforcement_point"] == "security matrix", recorded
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
    """D.47: a release whose record is absent, unverified or unreadable is refused."""
    root = _tree(tmp_path, record)
    monkeypatch.setattr(rel, "observe", _declared)
    assert rel.main(TAG, root=root) != 0
    captured = capsys.readouterr()
    assert "grants_unverified" in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()
