# tests/test_rel_002_rel.py
"""REL-002 is verified for release (F.98): a release without its verdict is refused.

THE RELEASE CHECK ITSELF IS DRIVEN: each proof calls its entry point on a fixture tree holding a
release:verify record, with the committed grader handoff declaration observed from the
repository, and reads its exit code, its announced reason, the tree it observed and the verdict
it leaves. The known-bad declaration keeps county values in the repository, which
runs.grader_handoff refuses, so restricted values would reach the shared level.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import grader_handoff_rel as rel
from grader_handoff import GraderHandoff, judge, observe
from release_verdict import VERDICTS
from release_verify import RECORDS, VerifyEvidence, VerifyRecord

REPO = Path(__file__).resolve().parent.parent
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


def _tree(root: Path, record: bool | str | None) -> Path:
    """A release record for TAG: verified, unverified, raw text or absent."""
    target = root / RECORDS / f"{TAG}.json"
    target.parent.mkdir(parents=True)
    if isinstance(record, bool):
        document = VerifyRecord(verified=record, evidence=EVIDENCE).model_dump_json()
        target.write_text(document, encoding="utf-8")
    elif record is not None:
        target.write_text(record, encoding="utf-8")
    return root


def _observing(monkeypatch: pytest.MonkeyPatch, observed: GraderHandoff) -> list[Path]:
    """The release sees `observed`; every tree it asks about is kept for the proof to read."""
    seen: list[Path] = []

    def answer(root: Path) -> GraderHandoff:
        seen.append(root)
        return observed

    monkeypatch.setattr(rel, "observe", answer)
    return seen


def _released(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = rel.main(TAG, root=root)
    captured = capsys.readouterr()
    said = json.loads(captured.out or "{}").get("message", "")
    return code, str(said), captured.out + captured.err


def test_a_release_without_the_rel_002_verdict_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.98: a release whose declaration keeps county values in the repo is refused, unkept."""
    broken = observe(REPO).model_copy(update={"county_values": "IN_REPO"})
    decision, why = judge(broken)
    assert decision.action != "proceed", why
    root = _tree(tmp_path, True)
    _observing(monkeypatch, broken)
    code, said, _ = _released(root, capsys)
    assert code != 0, said
    assert why in said, (why, said)
    assert not (root / VERDICTS / TAG).exists()


def test_a_release_holding_rel_002_records_its_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.98: a verified release whose released tree holds REL-002 records all four parts."""
    root = _tree(tmp_path, True)
    seen = _observing(monkeypatch, observe(REPO))
    code, said, _ = _released(root, capsys)
    assert code == 0, said
    assert seen == [root], seen
    kept = root / VERDICTS / TAG / "REL-002-REL.json"
    recorded = json.loads(kept.read_text(encoding="utf-8"))
    assert recorded["contract_id"] == GraderHandoff.CONTRACT_ID, recorded
    assert recorded["policy"] == "runs.grader_handoff", recorded
    assert recorded["enforcement_point"] == "grader handoff", recorded
    assert recorded["commit"] == COMMIT, recorded
    points = (REPO / "contracts" / "enforcement-points.toml").read_text(encoding="utf-8")
    declared = 'package = "runs.grader_handoff", kind = "gate", name = "grader handoff"'
    assert declared in points, "the recorded enforcement point is not a declared gate"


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
    """F.98: a release whose record is absent, unverified or unreadable is refused."""
    root = _tree(tmp_path, record)
    _observing(monkeypatch, observe(REPO))
    code, _, out = _released(root, capsys)
    assert code != 0, out
    assert "handoff_unverified" in out, out
    assert not (root / VERDICTS / TAG).exists()
