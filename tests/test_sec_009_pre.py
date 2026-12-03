# tests/test_sec_009_pre.py
"""Query-bound salted commitments are gated before merge (D.24, SEC-009).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import query_commitment
from check_all import GATES, selected
from query_commitment import DECLARATION

GATE = ("scripts/query_commitment.py",)
DECLARED = (
    'contract = "query-commitment/v1"\n'
    'capture = "STATEMENT_EXECUTION_API_AS_TEST_USER"\n'
    'record_written = "AT_ONCE_TO_RESTRICTED_VOLUME"\n'
    'record_fields = "STATEMENT_EXECUTOR_WAREHOUSE_PUBLICATION_POLICY_ROWS"\n'
    'row_form = "FIXED_ORDER_TYPED_JSON_WITH_PUBLICATION_ID"\n'
    'commitment = "SHA256_OF_SALT_AND_CANONICAL_RECORD"\n'
    'shared_level = "COMMITMENT_ONLY"\n'
    'review = "RECOMPUTE_AND_MATCH_QUERY_HISTORY"\n'
    'supplied_hash = "NEVER_ACCEPTED"\n'
)
MISSING = DECLARED.replace('review = "RECOMPUTE_AND_MATCH_QUERY_HISTORY"\n', "")
WRONG = DECLARED.replace('shared_level = "COMMITMENT_ONLY"', "shared_level = 1")
BREACHES = [
    pytest.param(
        '"STATEMENT_EXECUTION_API_AS_TEST_USER"',
        '"ADMIN_NOTEBOOK"',
        "each security query runs through the Statement Execution API as the test user",
        id="capture",
    ),
    pytest.param(
        '"AT_ONCE_TO_RESTRICTED_VOLUME"',
        '"FETCHED_LATER"',
        "the canonical record is written at once to the restricted Volume",
        id="record",
    ),
    pytest.param(
        '"STATEMENT_EXECUTOR_WAREHOUSE_PUBLICATION_POLICY_ROWS"',
        '"ROWS_ONLY"',
        "the record names the statement, executor, warehouse, publication, policy and rows",
        id="fields",
    ),
    pytest.param(
        '"FIXED_ORDER_TYPED_JSON_WITH_PUBLICATION_ID"',
        '"ANY_ORDER_TEXT"',
        "result rows are in a fixed order and typed JSON, each carrying its publication_id",
        id="rows",
    ),
    pytest.param(
        '"SHA256_OF_SALT_AND_CANONICAL_RECORD"',
        '"UNSALTED_SHA256"',
        "the commitment is SHA-256 of the salt and the canonical record",
        id="hash",
    ),
    pytest.param(
        '"COMMITMENT_ONLY"',
        '"RAW_RESULT"',
        "the shared level holds only the commitment",
        id="shared",
    ),
    pytest.param(
        '"RECOMPUTE_AND_MATCH_QUERY_HISTORY"',
        '"TRUST_THE_HASH"',
        "the reviewer recomputes the commitment and matches the statement in query history",
        id="review",
    ),
    pytest.param(
        '"NEVER_ACCEPTED"',
        '"ACCEPTED"',
        "an arbitrary supplied hash is never accepted",
        id="supplied",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = query_commitment.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_sec_009_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.24: the gate exits non-zero when a supplied hash may be accepted."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"NEVER_ACCEPTED"', '"ACCEPTED"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "an arbitrary supplied hash is never accepted" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_sec_009_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """D.24: every rule of runs.query_commitment fires on its own breach, through the gate."""
    assert DECLARED.count(before) == 1, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_query_commitment_gate_runs_in_ci() -> None:
    """D.24: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_query_commitment_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.24: a commitment declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
