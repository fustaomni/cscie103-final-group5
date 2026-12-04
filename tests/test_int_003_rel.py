# tests/test_int_003_rel.py
"""INT-003 is verified for release (F.81): a release without its verdict is refused.

THE RELEASE CHECK ITSELF IS DRIVEN: each proof calls its entry point on a fixture tree holding a
copy of the committed DAG declaration and job and a release:verify record, and reads its exit
code, its announced reason and the verdict it leaves.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

import job_dag_rel as rel
from job_dag import DAG, JOB
from release_verdict import VERDICTS
from release_verify import RECORDS, VerifyEvidence, VerifyRecord

REPO = Path(__file__).resolve().parent.parent
TAG = "v1.0.0"
COMMIT = "0" * 40
UNDECLARED = "depends on tasks the declared DAG does not give it"
UPSTREAM = re.compile(r"upstream = \[[^\]]*\]")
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


def _tree(root: Path, record: bool | str | None) -> Path:
    """The committed DAG and job beside a release record: verified, unverified, raw or absent."""
    for relative in (DAG, JOB):
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / relative, root / relative)
    target = root / RECORDS / f"{TAG}.json"
    target.parent.mkdir(parents=True)
    if isinstance(record, bool):
        document = VerifyRecord(verified=record, evidence=EVIDENCE).model_dump_json()
        target.write_text(document, encoding="utf-8")
    elif record is not None:
        target.write_text(record, encoding="utf-8")
    return root


def test_a_release_without_the_int_003_verdict_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.81: a release whose job waits on upstream its DAG no longer declares is refused."""
    root = _tree(tmp_path, True)
    text = (root / DAG).read_text(encoding="utf-8")
    changed = UPSTREAM.sub("upstream = []", text)
    assert changed != text
    (root / DAG).write_text(changed, encoding="utf-8")
    assert rel.main(TAG, root=root) != 0
    captured = capsys.readouterr()
    assert UNDECLARED in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()


def test_a_release_holding_int_003_records_its_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.81: a verified release whose job runs its declared DAG records all four parts."""
    root = _tree(tmp_path, True)
    assert rel.main(TAG, root=root) == 0, capsys.readouterr().out
    kept = root / VERDICTS / TAG / "INT-003-REL.json"
    recorded = json.loads(kept.read_text(encoding="utf-8"))
    assert recorded["contract_id"] == "job-dag/v1", recorded
    assert recorded["policy"] == "runs.job_dag", recorded
    assert recorded["enforcement_point"] == "job dag", recorded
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
    tmp_path: Path, capsys: pytest.CaptureFixture[str], record: bool | str | None
) -> None:
    """F.81: a release whose record is absent, unverified or unreadable is refused."""
    root = _tree(tmp_path, record)
    assert rel.main(TAG, root=root) != 0
    captured = capsys.readouterr()
    assert "dag_unverified" in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()


def test_a_release_whose_dag_cannot_be_read_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.81: a released tree whose declared DAG is not TOML is refused, never passed."""
    root = _tree(tmp_path, True)
    (root / DAG).write_text("[[tasks]\n", encoding="utf-8")
    assert rel.main(TAG, root=root) != 0
    captured = capsys.readouterr()
    assert "dag_unverified" in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()
