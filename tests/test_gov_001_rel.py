# tests/test_gov_001_rel.py
"""GOV-001 is verified for release (F.74): a release without its verdict is refused.

THE RELEASE CHECK ITSELF IS DRIVEN: each proof calls its entry point on a fixture tree holding a
release:verify record, and reads its exit code, its announced reason and the verdict it leaves.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import contracts_gate_rel as rel
from contracts_gate import ContractsGate, LayerEvidence, Status
from release_verdict import VERDICTS
from release_verify import RECORDS, VerifyEvidence, VerifyRecord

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


def _layers(status: Status) -> ContractsGate:
    """One governed layer whose package holds code, its schema in the given status."""
    layer = LayerEvidence(
        layer="bronze",
        package="bronze",
        schema_file="contracts/schemas/bronze.toml",
        status=status,
        implemented=("admit",),
    )
    return ContractsGate(layers=(layer,))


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


def test_a_release_without_the_gov_001_verdict_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.74: a release shipping code ahead of its agreed schema is refused, nothing recorded."""
    root = _tree(tmp_path, True)
    monkeypatch.setattr(rel, "observe", lambda _root: _layers("proposed"))
    assert rel.main(TAG, root=root) != 0
    captured = capsys.readouterr()
    assert "contracts_release_recorded" not in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()


def test_a_release_holding_gov_001_records_its_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.74: a verified release whose code follows agreed schemas records all four parts."""
    root = _tree(tmp_path, True)
    monkeypatch.setattr(rel, "observe", lambda _root: _layers("agreed"))
    assert rel.main(TAG, root=root) == 0, capsys.readouterr().out
    kept = root / VERDICTS / TAG / "GOV-001-REL.json"
    recorded = json.loads(kept.read_text(encoding="utf-8"))
    assert recorded["contract_id"] == "contracts-gate/v1", recorded
    assert recorded["policy"] == "runs.contracts_gate", recorded
    assert recorded["enforcement_point"] == "contracts:gate", recorded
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
    """F.74: a release whose record is absent, unverified or unreadable is refused."""
    root = _tree(tmp_path, record)
    monkeypatch.setattr(rel, "observe", lambda _root: _layers("agreed"))
    assert rel.main(TAG, root=root) != 0
    captured = capsys.readouterr()
    assert "contracts_unverified" in captured.out + captured.err
    assert not (root / VERDICTS / TAG).exists()
