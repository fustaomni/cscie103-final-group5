# tests/test_cov_001_pre.py
"""The frozen expected-coverage profile is gated before merge (B.34, COV-001).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import expected_coverage
from check_all import GATES, selected
from expected_coverage import COVERAGE

GATE = ("scripts/expected_coverage.py",)
DECLARED = (
    'contract = "expected-coverage/v1"\n'
    'built_from = "TRAINING_PERIOD_ONCE"\n'
    "local_day_hours = [23, 24, 25]\n"
    'effective_dating = ["valid_from", "valid_to", "profile_version"]\n'
    'row_changes = ["APPEND", "CLOSE_WITH_VALID_TO"]\n'
    'change_path = "REVIEWED_CONTRACT_PR"\n'
    'unexpected_unit = "REPORTED_COUNTED"\n'
    "absent_review_days = 7\n"
    "recompute_diff_rows = 0\n"
)
MISSING = DECLARED.replace('change_path = "REVIEWED_CONTRACT_PR"\n', "")
WRONG = DECLARED.replace("absent_review_days = 7", 'absent_review_days = "seven"')
BREACHES = [
    pytest.param(
        'built_from = "TRAINING_PERIOD_ONCE"',
        'built_from = "EACH_CHECKED_DAY"',
        "the expected coverage is built once from the training period, never from the day checked",
        id="source",
    ),
    pytest.param(
        "local_day_hours = [23, 24, 25]",
        "local_day_hours = [24]",
        "a local day has 23, 24 or 25 hours across clock changes",
        id="hours",
    ),
    pytest.param(
        '"valid_to", "profile_version"',
        '"valid_to"',
        "each profile row carries valid_from, valid_to and profile_version",
        id="dating",
    ),
    pytest.param(
        'row_changes = ["APPEND", "CLOSE_WITH_VALID_TO"]',
        'row_changes = ["APPEND", "EDIT"]',
        "profile rows are only appended or closed with valid_to, never edited",
        id="changes",
    ),
    pytest.param(
        'change_path = "REVIEWED_CONTRACT_PR"',
        'change_path = "DIRECT_EDIT"',
        "a profile change goes only through a reviewed contract PR",
        id="path",
    ),
    pytest.param(
        'unexpected_unit = "REPORTED_COUNTED"',
        'unexpected_unit = "IGNORED"',
        "a unit outside the profile is reported and counted, never ignored",
        id="unexpected",
    ),
    pytest.param(
        "absent_review_days = 7",
        "absent_review_days = 3",
        "a profiled unit absent 7 days is flagged for review",
        id="absent",
    ),
    pytest.param(
        "recompute_diff_rows = 0",
        "recompute_diff_rows = 2",
        "recomputing every past day must differ by 0 rows",
        id="recompute",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / COVERAGE).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = expected_coverage.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_cov_001_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.34: the gate exits non-zero when profile rows may be edited, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"CLOSE_WITH_VALID_TO"]', '"EDIT"]')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "profile rows are only appended or closed with valid_to, never edited" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_cov_001_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.34: every rule of runs.expected_coverage fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_expected_coverage_gate_runs_in_ci() -> None:
    """B.34: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_coverage_profile_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.34: a coverage declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert COVERAGE in said, said
