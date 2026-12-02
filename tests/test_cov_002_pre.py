# tests/test_cov_002_pre.py
"""The daily completeness state is gated before merge (B.35, COV-002).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import daily_completeness
from check_all import GATES, selected
from daily_completeness import COMPLETENESS

GATE = ("scripts/daily_completeness.py",)
DECLARED = (
    'contract = "daily-completeness/v1"\n'
    'grain = "BUSINESS_DATE"\n'
    'row_fields = ["source_available_at", "expected_record_count", '
    '"received_record_count", "last_reconciled_at", "status"]\n'
    'expected_from = "FROZEN_EXPECTED_COVERAGE"\n'
    'missing_slot_states = ["KNOWN_GAP", "INACTIVE", "LATE", "MISSING"]\n'
    "late_cutoff_days = 2\n"
    'statuses = ["PROVISIONAL", "COMPLETE", "CORRECTED", "FAILED"]\n'
    'complete_when = "RECEIVED_EQUALS_EXPECTED"\n'
    'failed_when = "MISSING_AFTER_CUTOFF"\n'
)
MISSING = DECLARED.replace('failed_when = "MISSING_AFTER_CUTOFF"\n', "")
WRONG = DECLARED.replace("late_cutoff_days = 2", 'late_cutoff_days = "two"')
BREACHES = [
    pytest.param(
        'grain = "BUSINESS_DATE"',
        'grain = "HOUR"',
        "ops_daily_completeness holds one row per business_date",
        id="grain",
    ),
    pytest.param(
        '"last_reconciled_at", "status"]',
        '"status"]',
        "each row carries source_available_at, both counts, last_reconciled_at and status",
        id="fields",
    ),
    pytest.param(
        '"FROZEN_EXPECTED_COVERAGE"',
        '"DAY_CHECKED"',
        "the expected count comes from the frozen expected-coverage profile",
        id="expected",
    ),
    pytest.param(
        '"LATE", "MISSING"]',
        '"MISSING"]',
        "each missing slot is KNOWN_GAP, INACTIVE, LATE or MISSING",
        id="slots",
    ),
    pytest.param(
        "late_cutoff_days = 2",
        "late_cutoff_days = 9",
        "a missing slot is LATE before the 2-day cutoff and MISSING after it",
        id="cutoff",
    ),
    pytest.param(
        '"CORRECTED", "FAILED"]',
        '"CORRECTED"]',
        "a day is PROVISIONAL, COMPLETE, CORRECTED or FAILED",
        id="statuses",
    ),
    pytest.param(
        '"RECEIVED_EQUALS_EXPECTED"',
        '"RECEIVED_AT_LEAST_90_PERCENT"',
        "a day is COMPLETE only when received equals expected",
        id="complete",
    ),
    pytest.param(
        '"MISSING_AFTER_CUTOFF"',
        '"NEVER"',
        "a day is FAILED when a slot is still MISSING after the cutoff",
        id="failed",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / COMPLETENESS).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = daily_completeness.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_cov_002_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.35: the gate exits non-zero when a day is called complete short of expected, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"RECEIVED_EQUALS_EXPECTED"', '"RECEIVED_AT_LEAST_90_PERCENT"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a day is COMPLETE only when received equals expected" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_cov_002_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.35: every rule of runs.daily_completeness fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_daily_completeness_gate_runs_in_ci() -> None:
    """B.35: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_completeness_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.35: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert COMPLETENESS in said, said
