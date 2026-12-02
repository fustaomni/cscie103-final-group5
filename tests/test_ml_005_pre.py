# tests/test_ml_005_pre.py
"""E.15: the promotion contract (ML-005) is gated before merge.

A Challenger replaces the Champion only on validation evidence, and the Champion alias moves
only through the promotion task. Every proof drives the gate's real entry point.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import model_promotion
from check_all import GATES, selected
from model_promotion import DECLARATION

GATE = ("scripts/model_promotion.py",)
DECLARED = (
    'contract = "model-promotion/v1"\n'
    'judged_on = "VALIDATION"\n'
    'checks = ["artifact_loads", "output_schema_matches", "mae_finite", '
    '"beats_seasonal_naive", "beats_champion_margin"]\n'
    "margin_percent = 2\n"
    'test_role = "REPORT_ONLY"\n'
    'alias_mover = "PROMOTION_TASK"\n'
    'decision_log = "ops_model_promotions"\n'
)
MISSING = DECLARED.replace('decision_log = "ops_model_promotions"\n', "")
WRONG = DECLARED.replace("margin_percent = 2", 'margin_percent = "two"')
BREACHES = [
    pytest.param(
        'judged_on = "VALIDATION"',
        'judged_on = "TEST"',
        "a promotion is judged on the validation period, never the test",
        id="period",
    ),
    pytest.param(
        '"mae_finite", ',
        "",
        "a Challenger passes mae_finite before it replaces the Champion",
        id="checks",
    ),
    pytest.param(
        "margin_percent = 2",
        "margin_percent = 1",
        "a Challenger beats the Champion by at least 2 percent",
        id="margin",
    ),
    pytest.param(
        'test_role = "REPORT_ONLY"',
        'test_role = "SELECTS"',
        "the test period only reports the selected model",
        id="test",
    ),
    pytest.param(
        'alias_mover = "PROMOTION_TASK"',
        'alias_mover = "ANYONE"',
        "the Champion alias moves only through the promotion task",
        id="alias",
    ),
    pytest.param(
        'decision_log = "ops_model_promotions"',
        'decision_log = "nowhere"',
        "each promotion decision is logged to ops_model_promotions",
        id="log",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = model_promotion.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ml_005_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.15: the gate exits non-zero when the alias could move outside the promotion task."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('alias_mover = "PROMOTION_TASK"', 'alias_mover = "ANYONE"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the Champion alias moves only through the promotion task" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ml_005_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """E.15: every rule of runs.model_promotion fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_model_promotion_gate_runs_in_ci() -> None:
    """E.15: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_promotion_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """E.15: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
