# tests/test_ml_007_pre.py
"""E.17: the immutable first-accepted forecast (ML-007) is gated before merge.

The first forecast accepted for a target hour on the full grain is kept: the MERGE only
inserts when not matched, every accepted row is stamped, and a later forecast is logged.
Every proof drives the gate's real entry point.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import forecast_acceptance
from check_all import GATES, selected
from forecast_acceptance import DECLARATION

GATE = ("scripts/forecast_acceptance.py",)
DECLARED = (
    'contract = "forecast-acceptance/v1"\n'
    'key = ["county", "is_business", "product_type", "is_consumption", "datetime"]\n'
    'matched_action = "none"\n'
    'stamp = "accepted_at"\n'
    'rejected_log = "ops_rejected_forecasts"\n'
)
MISSING = DECLARED.replace('rejected_log = "ops_rejected_forecasts"\n', "")
WRONG = DECLARED.replace('matched_action = "none"', "matched_action = 7")
BREACHES = [
    pytest.param(
        '"is_consumption", "datetime"]',
        '"is_consumption"]',
        "a forecast is accepted once per target hour keyed on datetime",
        id="key",
    ),
    pytest.param(
        'matched_action = "none"',
        'matched_action = "update"',
        "an accepted forecast is never updated",
        id="matched",
    ),
    pytest.param(
        'stamp = "accepted_at"',
        'stamp = "scored_at"',
        "every accepted forecast is stamped with accepted_at",
        id="stamp",
    ),
    pytest.param(
        'rejected_log = "ops_rejected_forecasts"',
        'rejected_log = "nowhere"',
        "a later forecast for an accepted key is logged to ops_rejected_forecasts",
        id="log",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = forecast_acceptance.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ml_007_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.17: the gate exits non-zero when scoring would update an accepted forecast."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('matched_action = "none"', 'matched_action = "update"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "an accepted forecast is never updated" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ml_007_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """E.17: every rule of runs.forecast_acceptance fires on its own breach."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_forecast_acceptance_gate_runs_in_ci() -> None:
    """E.17: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_forecast_acceptance_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """E.17: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
