# tests/test_slv_003_pre.py
"""Deterministic record dispositions are gated before merge (B.27, SLV-003).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import record_dispositions
from check_all import GATES, selected
from record_dispositions import DECLARATION

GATE = ("scripts/record_dispositions.py",)
DECLARED = (
    'contract = "record-dispositions/v1"\n'
    'dispositions = ["ACCEPTED_CURRENT", "SUPERSEDED", "DUPLICATE", "CONFLICTED", "QUARANTINED", '
    '"EXCLUDED"]\n'
    'precedence = ["QUARANTINED", "CONFLICTED", "DUPLICATE", "SUPERSEDED", "ACCEPTED_CURRENT"]\n'
    'current = "ONE_PER_RECORD"\n'
    'conflict_scope = "RULE_PASSING_ONLY"\n'
    'superseded = "LOWER_DATA_BLOCK_ID"\n'
    'duplicate_winner = "SMALLEST_SOURCE_SHA_ROW"\n'
    'conservation = "DISTINCT_IDS_EQUAL_DISPOSITIONS"\n'
    'aggregates = "CONTRIBUTING_IDS"\n'
    'bronze = "EVERY_PHYSICAL_RECORD"\n'
)
MISSING = DECLARED.replace('bronze = "EVERY_PHYSICAL_RECORD"\n', "")
WRONG = DECLARED.replace('current = "ONE_PER_RECORD"', "current = 1")
BREACHES = [
    pytest.param(
        '"QUARANTINED", "EXCLUDED"]',
        '"QUARANTINED"]',
        "each record takes one of the six declared dispositions",
        id="set",
    ),
    pytest.param(
        '"DUPLICATE", "SUPERSEDED", "ACCEPTED_CURRENT"]',
        '"SUPERSEDED", "DUPLICATE", "ACCEPTED_CURRENT"]',
        "dispositions follow QUARANTINED > CONFLICTED > DUPLICATE > SUPERSEDED > ACCEPTED_CURRENT",
        id="precedence",
    ),
    pytest.param(
        '"ONE_PER_RECORD"',
        '"MANY_PER_RECORD"',
        "each bronze source_record_id has one current disposition",
        id="current",
    ),
    pytest.param(
        '"RULE_PASSING_ONLY"',
        '"ALL_RECORDS"',
        "duplicate and conflict detection compares only rule-passing records",
        id="scope",
    ),
    pytest.param(
        '"LOWER_DATA_BLOCK_ID"',
        '"ARRIVAL_ORDER"',
        "the same key with a lower data_block_id is SUPERSEDED",
        id="superseded",
    ),
    pytest.param(
        '"SMALLEST_SOURCE_SHA_ROW"',
        '"FIRST_SEEN"',
        "the accepted duplicate is the smallest source, content SHA-256 and row number",
        id="duplicate",
    ),
    pytest.param(
        '"DISTINCT_IDS_EQUAL_DISPOSITIONS"',
        '"ROW_COUNTS"',
        "distinct ids equal the sum over dispositions",
        id="conservation",
    ),
    pytest.param(
        '"CONTRIBUTING_IDS"',
        '"RAW_ROW_COUNTS"',
        "aggregates reconcile through contributing ids, never raw row counts",
        id="aggregates",
    ),
    pytest.param(
        '"EVERY_PHYSICAL_RECORD"',
        '"DEDUPED"',
        "bronze keeps every physical record and dedups only in silver",
        id="bronze",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = record_dispositions.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_slv_003_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.27: the gate exits non-zero when a record may hold two current dispositions."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"ONE_PER_RECORD"', '"MANY_PER_RECORD"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "each bronze source_record_id has one current disposition" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_slv_003_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.27: every rule of runs.record_dispositions fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_record_dispositions_gate_runs_in_ci() -> None:
    """B.27: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param("contract = [\\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_dispositions_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.27: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
