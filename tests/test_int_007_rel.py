# tests/test_int_007_rel.py
"""INT-007 is verified for release (F.78): a release without its verdict is refused.

THE RELEASE CHECK ITSELF IS DRIVEN: each proof calls its entry point on a fixture tree holding a
release:verify record, with the committed identities observed from the repository, and reads its
exit code, its announced reason, the tree it observed and the verdict it leaves.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import identity_smoke_rel as rel
from identity_smoke import IdentityProof, judge, observe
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


def _observing(monkeypatch: pytest.MonkeyPatch, observed: IdentityProof) -> list[Path]:
    """The release sees `observed`; every tree it asks about is kept for the proof to read."""
    seen: list[Path] = []

    def answer(root: Path) -> IdentityProof:
        seen.append(root)
        return observed

    monkeypatch.setattr(rel, "observe", answer)
    return seen


def _released(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = rel.main(TAG, root=root)
    captured = capsys.readouterr()
    said = json.loads(captured.out or "{}").get("message", "")
    return code, str(said), captured.out + captured.err


def test_a_release_without_the_int_007_verdict_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.78: a release whose first identity declares no probe is refused, nothing kept."""
    committed = observe(REPO)
    emptied = committed.identities[0].model_copy(update={"probes": ()})
    broken = committed.model_copy(update={"identities": (emptied, *committed.identities[1:])})
    decision, why = judge(broken)
    assert decision.action != "proceed", why
    root = _tree(tmp_path, True)
    _observing(monkeypatch, broken)
    code, said, _ = _released(root, capsys)
    assert code != 0, said
    assert why in said, (why, said)
    assert not (root / VERDICTS / TAG).exists()


def test_a_release_holding_int_007_records_its_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.78: a verified release whose released tree holds INT-007 records all four parts."""
    root = _tree(tmp_path, True)
    seen = _observing(monkeypatch, observe(REPO))
    code, said, _ = _released(root, capsys)
    assert code == 0, said
    assert seen == [root], seen
    kept = root / VERDICTS / TAG / "INT-007-REL.json"
    recorded = json.loads(kept.read_text(encoding="utf-8"))
    assert recorded["contract_id"] == "identity-proof/v1", recorded
    assert recorded["policy"] == "runs.identity_smoke", recorded
    assert recorded["enforcement_point"] == "identity smoke", recorded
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
    """F.78: a release whose record is absent, unverified or unreadable is refused."""
    root = _tree(tmp_path, record)
    _observing(monkeypatch, observe(REPO))
    code, _, out = _released(root, capsys)
    assert code != 0, out
    assert "identities_unverified" in out, out
    assert not (root / VERDICTS / TAG).exists()


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_release_whose_identities_cannot_be_observed_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure: Exception,
) -> None:
    """F.78: a released tree whose identities cannot be read is refused, never passed."""

    def unreadable(_root: Path) -> IdentityProof:
        raise failure

    monkeypatch.setattr(rel, "observe", unreadable)
    root = _tree(tmp_path, True)
    code, _, out = _released(root, capsys)
    assert code != 0, out
    assert "identities_unverified" in out, out
    assert not (root / VERDICTS / TAG).exists()
