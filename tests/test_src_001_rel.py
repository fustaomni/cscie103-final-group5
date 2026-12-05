# tests/test_src_001_rel.py
"""train.csv's profile and approval is verified for release (C.30, SRC-001 REL).

THE RELEASE CHECK ITSELF IS DRIVEN: each proof calls its entry point on a fixture tree holding
an approvals file and a release:verify record, judged by the real runs.source_approval, and
reads its exit code, its announced reason and the verdict it leaves.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import source_approval_rel as rel
from release_verdict import VERDICTS
from release_verify import RECORDS, VerifyEvidence, VerifyRecord
from source_approval import APPROVALS, SOURCES, Approvals

TAG = "v1.0.0"
COMMIT = "0" * 40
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


def _tree(root: Path, approved: tuple[str, ...], record: bool | str | None) -> Path:
    """Approvals for every source, and a release record verified, unverified, raw or absent."""
    lines = [f'contract = "{Approvals.CONTRACT_ID}"']
    for source in SOURCES:
        state = "APPROVED" if source in approved else "PROFILED"
        lines += ["", "[[approvals]]", f'source = "{source}"', 'profile = "p"']
        lines += ['schema_hash = "h"', f'state = "{state}"']
    (root / APPROVALS).parent.mkdir(parents=True, exist_ok=True)
    (root / APPROVALS).write_text("\n".join(lines) + "\n", encoding="utf-8")
    target = root / RECORDS / f"{TAG}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(record, bool):
        document = VerifyRecord(verified=record, evidence=EVIDENCE).model_dump_json()
        target.write_text(document, encoding="utf-8")
    elif record is not None:
        target.write_text(record, encoding="utf-8")
    return root


def test_a_release_without_the_src_001_verdict_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """C.30: a release whose train source is not approved is refused, and nothing is recorded."""
    root = _tree(tmp_path, ("client",), True)
    assert rel.main(TAG, "train", root=root) != 0
    captured = capsys.readouterr()
    assert "train" in captured.out + captured.err
    assert "source_release_recorded" not in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()


def test_a_release_holding_src_001_records_its_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """C.30: a verified release whose train source is approved records all four parts."""
    root = _tree(tmp_path, ("train",), True)
    assert rel.main(TAG, "train", root=root) == 0, capsys.readouterr().out
    kept = root / VERDICTS / TAG / "SRC-001-REL.json"
    recorded = json.loads(kept.read_text(encoding="utf-8"))
    assert recorded["contract_id"] == "source-approval/v2", recorded
    assert recorded["policy"] == "runs.source_approval", recorded
    assert recorded["enforcement_point"] == "source approval", recorded
    assert recorded["proof"] == (
        "tests/test_src_001_run.py::test_a_run_breaking_src_001_is_refused"
    ), recorded
    assert recorded["commit"] == COMMIT, recorded


@pytest.mark.parametrize(
    ("source", "record"),
    [
        pytest.param("train", None, id="absent"),
        pytest.param("train", False, id="unverified"),
        pytest.param("train", "{", id="not-json"),
        pytest.param("undeclared", True, id="undeclared-source"),
    ],
)
def test_a_release_with_no_verified_record_fails_closed(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    source: str,
    record: bool | str | None,
) -> None:
    """C.30: an absent, unverified or unreadable record, or an undeclared source, is refused."""
    root = _tree(tmp_path, ("train",), record)
    assert rel.main(TAG, source, root=root) != 0
    captured = capsys.readouterr()
    assert "source_unverified" in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()
