# tests/test_int_002_rel.py
"""INT-002 is verified for release (F.80): a release without its verdict is refused.

THE RELEASE CHECK ITSELF IS DRIVEN: each proof calls its entry point on a fixture tree holding a
copy of the committed two-run records and a release:verify record, and reads its exit code, its
announced reason and the verdict it leaves.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import idempotency_rel as rel
from idempotency import RECORDS, judge, observe
from release_verdict import VERDICTS
from release_verify import RECORDS as RELEASES
from release_verify import VerifyEvidence, VerifyRecord

REPO = Path(__file__).resolve().parent.parent
TAG = "v1.0.0"
COMMIT = "0" * 40
CHANGED = (
    'contract = "run-records/v1"\n'
    "[[pairs]]\n"
    "[pairs.first]\n"
    'run_id = "first"\n'
    "[[pairs.first.tables]]\n"
    'table = "gold.fact_energy_hourly"\n'
    "row_count = 3\n"
    'content_hash = "sha256:aaa"\n'
    "[pairs.second]\n"
    'run_id = "second"\n'
    "[[pairs.second.tables]]\n"
    'table = "gold.fact_energy_hourly"\n'
    "row_count = 4\n"
    'content_hash = "sha256:aaa"\n'
)
HELD = CHANGED.replace("row_count = 4", "row_count = 3")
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
    """The committed two-run records beside a release record: verified, unverified, raw, absent."""
    (root / RECORDS).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPO / RECORDS, root / RECORDS)
    target = root / RELEASES / f"{TAG}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(record, bool):
        document = VerifyRecord(verified=record, evidence=EVIDENCE).model_dump_json()
        target.write_text(document, encoding="utf-8")
    elif record is not None:
        target.write_text(record, encoding="utf-8")
    return root


def _released(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = rel.main(TAG, root=root)
    captured = capsys.readouterr()
    said = json.loads(captured.out or "{}").get("message", "")
    return code, str(said), captured.out + captured.err


def test_a_release_without_the_int_002_verdict_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.80: a release whose second run changed a row count is refused, nothing kept."""
    root = _tree(tmp_path, True)
    (root / RECORDS).write_text(CHANGED, encoding="utf-8")
    decision, why = judge(observe(root).pairs[0])
    assert decision.action != "proceed", why
    code, said, _ = _released(root, capsys)
    assert code != 0, said
    assert why in said, (why, said)
    assert not (root / VERDICTS / TAG).exists()


def test_a_release_holding_int_002_records_its_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.80: a verified release whose two-run records hold INT-002 records all four parts."""
    root = _tree(tmp_path, True)
    (root / RECORDS).write_text(HELD, encoding="utf-8")
    code, said, _ = _released(root, capsys)
    assert code == 0, said
    kept = root / VERDICTS / TAG / "INT-002-REL.json"
    recorded = json.loads(kept.read_text(encoding="utf-8"))
    assert recorded["contract_id"] == "idempotency/v1", recorded
    assert recorded["policy"] == "runs.idempotency", recorded
    assert recorded["enforcement_point"] == "idempotency", recorded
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
    """F.80: a release whose record is absent, unverified or unreadable is refused."""
    root = _tree(tmp_path, record)
    code, _, out = _released(root, capsys)
    assert code != 0, out
    assert "idempotency_unverified" in out, out
    assert not (root / VERDICTS / TAG).exists()


def test_a_release_whose_run_records_cannot_be_read_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.80: a released tree whose two-run records are not TOML is refused, never passed."""
    root = _tree(tmp_path, True)
    (root / RECORDS).write_text("contract = [\n", encoding="utf-8")
    code, _, out = _released(root, capsys)
    assert code != 0, out
    assert "idempotency_unverified" in out, out
    assert not (root / VERDICTS / TAG).exists()


def test_a_release_with_no_run_record_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.145: a verified release whose run records hold no pair is refused, nothing kept."""
    root = _tree(tmp_path, True)
    (root / RECORDS).write_text('contract = "run-records/v1"\npairs = []\n', encoding="utf-8")
    code, _, out = _released(root, capsys)
    assert code != 0, out
    assert "idempotency_unverified" in out, out
    assert not (root / VERDICTS / TAG).exists()
