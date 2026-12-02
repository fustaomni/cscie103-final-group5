# tests/test_ing_004_pre.py
"""Record identity, rescued data and keyed quarantine are gated before merge (B.21, ING-004).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import record_identity
from check_all import GATES, selected
from record_identity import DECLARATION

GATE = ("scripts/record_identity.py",)
DECLARED = (
    'contract = "record-identity/v1"\n'
    'identity_parts = ["source", "content_sha256", "source_row_number"]\n'
    'identity_written_in = "BRONZE"\n'
    "recomputed_downstream = false\n"
    'parse_mode = "PERMISSIVE"\n'
    'rescue_column = "_rescued_data"\n'
    'rescued_batch = "RAISE_BEFORE_APPEND"\n'
    'quarantine_keys = ["record_id", "rule_id"]\n'
    'quarantine_write = "MERGE_INSERT_WHEN_NOT_MATCHED"\n'
    'silver_merge_key = "BUSINESS_KEY"\n'
    "uses_txn_app_id = false\n"
)
MISSING = DECLARED.replace('quarantine_write = "MERGE_INSERT_WHEN_NOT_MATCHED"\n', "")
WRONG = DECLARED.replace(
    'identity_parts = ["source", "content_sha256", "source_row_number"]',
    'identity_parts = "source"',
)
BREACHES = [
    pytest.param(
        '"content_sha256", "source_row_number"]',
        '"content_sha256"]',
        "each record id is its source, content SHA-256 and source row number, exactly",
        id="parts",
    ),
    pytest.param(
        '"BRONZE"',
        '"SILVER"',
        "the record id is written once, into bronze, from the numbered copy",
        id="written",
    ),
    pytest.param(
        "recomputed_downstream = false",
        "recomputed_downstream = true",
        "the record id is never recomputed downstream",
        id="recomputed",
    ),
    pytest.param(
        '"PERMISSIVE"',
        '"DROPMALFORMED"',
        "bronze parses against the contract schema in PERMISSIVE mode",
        id="mode",
    ),
    pytest.param(
        '"_rescued_data"',
        '"_corrupt_record"',
        "values bronze cannot parse are rescued into _rescued_data",
        id="rescue",
    ),
    pytest.param(
        '"RAISE_BEFORE_APPEND"',
        '"APPEND_AND_WARN"',
        "a batch holding rescued data raises before it is appended",
        id="rescued",
    ),
    pytest.param(
        '["record_id", "rule_id"]',
        '["record_id"]',
        "a violation is one row per record id and rule id",
        id="keys",
    ),
    pytest.param(
        '"MERGE_INSERT_WHEN_NOT_MATCHED"',
        '"APPEND"',
        "a violation is written by MERGE and inserted only when not matched",
        id="write",
    ),
    pytest.param(
        '"BUSINESS_KEY"',
        '"RECORD_ID"',
        "silver merges on the business key",
        id="silver",
    ),
    pytest.param(
        "uses_txn_app_id = false",
        "uses_txn_app_id = true",
        "a replay is made idempotent by the keys, not by txnAppId",
        id="txn",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = record_identity.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ing_004_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.21: the gate exits non-zero when violations would be appended on a replay, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"MERGE_INSERT_WHEN_NOT_MATCHED"', '"APPEND"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a violation is written by MERGE and inserted only when not matched" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ing_004_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.21: every rule of runs.record_identity fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_record_identity_gate_runs_in_ci() -> None:
    """B.21: wired, not just written: one gate, selected by CI in either toolchain."""
    gates = [spec for spec in GATES if spec.command[-1:] == GATE]
    assert len(gates) == 1, GATES
    (gate,) = gates
    assert gate.runs_in_ci, gate
    for toolchain in ("nix", "mise"):
        ran = selected(GATES, hooks=False, ci=True, toolchain=toolchain)
        assert gate in ran, (toolchain, [spec.name for spec in ran])


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("contract = [\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_identity_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.21: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
