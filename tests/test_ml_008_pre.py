# tests/test_ml_008_pre.py
"""E.18: matched-only unbiased evaluation (ML-008) is gated before merge.

A prediction joins its actual on the full grain and matches at most one actual; MAE is scored
on matched pairs only, and a forecast without a revealed actual is counted as PENDING. Every
proof drives the gate's real entry point.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import matched_evaluation
from check_all import GATES, selected
from matched_evaluation import DECLARATION

GATE = ("scripts/matched_evaluation.py",)
DECLARED = (
    'contract = "matched-evaluation/v1"\n'
    'grain = ["county", "is_business", "product_type", "is_consumption", "datetime"]\n'
    "actuals_per_prediction = 1\n"
    'scored_on = "MATCHED"\n'
    'unmatched = "PENDING"\n'
)
MISSING = DECLARED.replace('unmatched = "PENDING"\n', "")
WRONG = DECLARED.replace("actuals_per_prediction = 1", 'actuals_per_prediction = "one"')
BREACHES = [
    pytest.param(
        '"is_consumption", "datetime"]',
        '"is_consumption"]',
        "a prediction joins its actual on datetime",
        id="grain",
    ),
    pytest.param(
        "actuals_per_prediction = 1",
        "actuals_per_prediction = 2",
        "each prediction matches at most one actual",
        id="fanout",
    ),
    pytest.param(
        'scored_on = "MATCHED"',
        'scored_on = "ALL"',
        "MAE is scored on matched pairs only",
        id="scored",
    ),
    pytest.param(
        'unmatched = "PENDING"',
        'unmatched = "ZERO_ERROR"',
        "never scored as zero error",
        id="pending",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = matched_evaluation.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ml_008_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.18: the gate exits non-zero when MAE would score forecasts without an actual."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('scored_on = "MATCHED"', 'scored_on = "ALL"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "MAE is scored on matched pairs only" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ml_008_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """E.18: every rule of runs.matched_evaluation fires on its own breach."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_matched_evaluation_gate_runs_in_ci() -> None:
    """E.18: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_matched_evaluation_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """E.18: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
