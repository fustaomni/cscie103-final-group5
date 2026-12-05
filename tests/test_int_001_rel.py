# tests/test_int_001_rel.py
"""INT-001 is verified for release (F.79): a release without its verdict is refused.

THE RELEASE CHECK ITSELF IS DRIVEN: each proof calls its entry point on a fixture tree holding a
copy of the committed gate, skeleton and registry and a release:verify record, and reads its exit
code, its announced reason and the verdict it leaves.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

import skeleton_gate_rel as rel
from release_verdict import VERDICTS
from release_verify import RECORDS, VerifyEvidence, VerifyRecord
from skeleton_gate import GATE, ORDER, SKELETON

REPO = Path(__file__).resolve().parent.parent
TAG = "v1.0.0"
COMMIT = "0" * 40
UNREGISTERED = "ZZZ-999"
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
    """The committed skeleton beside a release record: verified, unverified, raw text or absent."""
    (root / "contracts").mkdir(parents=True)
    for name in (GATE, SKELETON, ORDER):
        shutil.copyfile(REPO / name, root / name)
    target = root / RECORDS / f"{TAG}.json"
    target.parent.mkdir(parents=True)
    if isinstance(record, bool):
        document = VerifyRecord(verified=record, evidence=EVIDENCE).model_dump_json()
        target.write_text(document, encoding="utf-8")
    elif record is not None:
        target.write_text(record, encoding="utf-8")
    return root


def test_a_release_without_the_int_001_verdict_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.79: a release whose skeleton names an unregistered contract is refused, nothing kept."""
    root = _tree(tmp_path, True)
    text = (root / GATE).read_text(encoding="utf-8")
    changed = re.sub(r'governs = "[^"]+"', f'governs = "{UNREGISTERED}"', text, count=1)
    assert changed != text
    (root / GATE).write_text(changed, encoding="utf-8")
    assert rel.main(TAG, root=root) != 0
    captured = capsys.readouterr()
    assert UNREGISTERED in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()


def test_a_release_holding_int_001_records_its_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.79: a verified release whose skeleton holds records all four parts."""
    root = _tree(tmp_path, True)
    assert rel.main(TAG, root=root) == 0, capsys.readouterr().out
    kept = root / VERDICTS / TAG / "INT-001-REL.json"
    recorded = json.loads(kept.read_text(encoding="utf-8"))
    assert recorded["contract_id"] == "skeleton-gate/v1", recorded
    assert recorded["policy"] == "runs.skeleton_gate", recorded
    assert recorded["enforcement_point"] == "walking skeleton", recorded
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
    """F.79: a release whose record is absent, unverified or unreadable is refused."""
    root = _tree(tmp_path, record)
    assert rel.main(TAG, root=root) != 0
    captured = capsys.readouterr()
    assert "skeleton_unverified" in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()
