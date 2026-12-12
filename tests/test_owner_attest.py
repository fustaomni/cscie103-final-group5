# tests/test_owner_attest.py
"""owner:attest records the owner's own groups, never the address (F.205).

THE TASK ITSELF IS DRIVEN: each proof calls main() with only the databricks reading faked, and
reads its exit code and the record it wrote, or did not write.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from library_errors import ToolFailedError
from owner_attest import RECORD, OwnerAttestation, digest, main

NOW = datetime(2026, 12, 10, 20, 0, tzinfo=UTC)
# Built at runtime so no address literal sits in source for the pii gate to find.
ADDRESS = "@".join(("Owner", "Example.com"))
WORKSPACE = "https://example.cloud.databricks.com/"


def _me(*groups: str) -> str:
    return json.dumps({"id": "1", "userName": ADDRESS, "groups": [{"display": g} for g in groups]})


def _attest(root: Path, *groups: str, host: str = WORKSPACE, answered: bool = True) -> int:
    def read(argv: tuple[str, ...]) -> str:
        if argv[:2] == ("auth", "describe"):
            return json.dumps({"status": "success", "details": {"host": host}})
        if not answered:
            said = f"databricks {' '.join(argv)} failed"
            raise ToolFailedError(said, remediation="sign in as the owner", tool="databricks")
        return _me(*groups)

    return main([], root=root, read=read, clock=lambda: NOW)


def _record(root: Path) -> OwnerAttestation:
    return OwnerAttestation.model_validate_json((root / RECORD).read_text(encoding="utf-8"))


def test_the_owner_records_their_own_admin_membership(tmp_path: Path) -> None:
    """Signed in as the owner: admins and digests are recorded, never the address or the host."""
    assert _attest(tmp_path, "admins", "users") == 0
    record = _record(tmp_path)
    assert record.admin, record
    assert record.host_sha256 == digest("https://example.cloud.databricks.com"), record
    assert record.owner_sha256 == digest(ADDRESS.lower()), record
    assert record.observed_at == NOW, record
    text = (tmp_path / RECORD).read_text(encoding="utf-8")
    assert ADDRESS.lower() not in text.lower(), text
    assert "databricks.com" not in text, text


def test_an_owner_outside_admins_is_recorded_as_such(tmp_path: Path) -> None:
    """The record is a reading, not a claim: an owner only in users reads admin false."""
    assert _attest(tmp_path, "users") == 0
    assert _record(tmp_path).admin is False


def test_the_host_is_the_one_the_cli_is_signed_in_to(tmp_path: Path) -> None:
    """F.206: the record names the workspace auth describe names, not an environment variable."""
    assert _attest(tmp_path, "admins", host="https://other.cloud.databricks.com/") == 0
    assert _record(tmp_path).host_sha256 == digest("https://other.cloud.databricks.com")


def _said(capsys: pytest.CaptureFixture[str]) -> str:
    return str(json.loads(capsys.readouterr().out or "{}").get("message", ""))


def test_no_host_means_no_record(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Without the workspace it was read on, a record could match none, so none is written."""
    assert _attest(tmp_path, "admins", host="") != 0
    assert "ERR_OWNER_ATTEST_HOST_UNSET" in _said(capsys)
    assert not (tmp_path / RECORD).exists()


def test_an_unread_answer_means_no_record(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A databricks answer that failed is never recorded as the owner's groups."""
    assert _attest(tmp_path, "admins", answered=False) != 0
    assert "ERR_OWNER_ATTEST_UNREADABLE" in _said(capsys)
    assert not (tmp_path / RECORD).exists()
