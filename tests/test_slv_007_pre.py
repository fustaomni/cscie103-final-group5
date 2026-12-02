# tests/test_slv_007_pre.py
"""A schema change is a backward-compatible migration, gated before merge (B.32, SLV-007).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import schema_migration
from check_all import GATES, selected
from schema_migration import MIGRATION

GATE = ("scripts/schema_migration.py",)
DECLARED = (
    'contract = "schema-migration/v1"\n'
    'change = "ADD_COLUMN"\n'
    'nullability = "NULLABLE"\n'
    'crash_point = "AFTER_ALTER_BEFORE_READER"\n'
    'old_reader = "DECLARED_COLUMNS"\n'
    'checkpoint = "SAME"\n'
    'business_state = "EQUALS_CLEAN_RUN"\n'
    'reruns = ["model_signature", "dashboard_saved_queries"]\n'
)
MISSING = DECLARED.replace('checkpoint = "SAME"\n', "")
WRONG = DECLARED.replace('change = "ADD_COLUMN"', "change = 1")
BREACHES = [
    pytest.param(
        'change = "ADD_COLUMN"',
        'change = "DROP_COLUMN"',
        "a schema change must only add a column",
        id="change",
    ),
    pytest.param(
        'nullability = "NULLABLE"',
        'nullability = "NOT_NULL"',
        "an added column must be nullable",
        id="nullable",
    ),
    pytest.param(
        'crash_point = "AFTER_ALTER_BEFORE_READER"',
        'crash_point = "BEFORE_ALTER"',
        "the crash proof must kill after ALTER TABLE, before the new reader deploys",
        id="crash",
    ),
    pytest.param(
        'old_reader = "DECLARED_COLUMNS"',
        'old_reader = "ALL_COLUMNS"',
        "the old reader must write only its declared columns",
        id="reader",
    ),
    pytest.param(
        'checkpoint = "SAME"',
        'checkpoint = "NEW"',
        "the new reader must deploy on the same checkpoint",
        id="checkpoint",
    ),
    pytest.param(
        'business_state = "EQUALS_CLEAN_RUN"',
        'business_state = "DIFFERS"',
        "business state after the crash must equal a clean run",
        id="state",
    ),
    pytest.param(
        '"model_signature", ',
        "",
        "the model signature check and every dashboard saved query must rerun",
        id="reruns",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / MIGRATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = schema_migration.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_slv_007_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.32: the gate exits non-zero when an added column is NOT NULL, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('nullability = "NULLABLE"', 'nullability = "NOT_NULL"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "an added column must be nullable" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_slv_007_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.32: every rule of runs.schema_migration fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_schema_migration_gate_runs_in_ci() -> None:
    """B.32: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_migration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.32: a migration declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert MIGRATION in said, said
