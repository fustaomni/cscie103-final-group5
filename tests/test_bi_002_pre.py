# tests/test_bi_002_pre.py
"""The row-status contract is gated before merge (D.26, BI-002).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import row_statuses
from check_all import GATES, selected
from row_statuses import DECLARATION

GATE = ("scripts/row_statuses.py",)
DECLARED = (
    'contract = "row-statuses/v1"\n'
    'statuses = ["MATCHED", "PENDING_ACTUAL", "NO_FORECAST"]\n'
    'error_on = "MATCHED_ONLY"\n'
    "duplicate_grain_keys = 0\n"
    'predictions_kept = "EVERY_PREDICTION"\n'
    'actuals_kept = "EVERY_ACTUAL"\n'
    'energy_totals = "EQUAL_FACT_TOTALS"\n'
    'checked_as = ["harju_readers", "other_counties_readers"]\n'
)
MISSING = DECLARED.replace('error_on = "MATCHED_ONLY"\n', "")
WRONG = DECLARED.replace("duplicate_grain_keys = 0", 'duplicate_grain_keys = "none"')
BREACHES = [
    pytest.param(
        '["MATCHED", "PENDING_ACTUAL", "NO_FORECAST"]',
        '["MATCHED", "PENDING_ACTUAL"]',
        "every row carries one of the three statuses",
        id="statuses",
    ),
    pytest.param(
        '"MATCHED_ONLY"',
        '"EVERY_ROW"',
        "the error is computed only on MATCHED rows",
        id="error",
    ),
    pytest.param(
        "duplicate_grain_keys = 0",
        "duplicate_grain_keys = 2",
        "no grain key repeats in report_published",
        id="duplicates",
    ),
    pytest.param(
        '"EVERY_PREDICTION"',
        '"SCORED_PREDICTIONS"',
        "every prediction is kept, pending its actual",
        id="predictions",
    ),
    pytest.param(
        '"EVERY_ACTUAL"',
        '"FORECAST_ACTUALS"',
        "every actual is kept, with or without a forecast",
        id="actuals",
    ),
    pytest.param(
        '"EQUAL_FACT_TOTALS"',
        '"MATCHED_TOTALS"',
        "energy totals equal the fact totals",
        id="totals",
    ),
    pytest.param(
        '["harju_readers", "other_counties_readers"]',
        '["harju_readers"]',
        "the statuses are checked as both regional test users",
        id="readers",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = row_statuses.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_bi_002_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.26: the gate exits non-zero when the error is computed on more than MATCHED rows."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"MATCHED_ONLY"', '"EVERY_ROW"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the error is computed only on MATCHED rows" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_bi_002_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """D.26: every rule of runs.row_statuses fires on its own breach, through the gate."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_row_statuses_gate_runs_in_ci() -> None:
    """D.26: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_row_statuses_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.26: a row-status declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
