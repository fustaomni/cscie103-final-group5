# tests/test_ml_003_pre.py
"""The temporal split and baseline is gated before merge (E.13, ML-003).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import temporal_split
from check_all import GATES, selected
from temporal_split import DECLARATION

GATE = ("scripts/temporal_split.py",)
DECLARED = (
    'contract = "temporal-split/v1"\n'
    'split = "BY_TIME"\n'
    'shuffle = "NEVER"\n'
    "validation_weeks = 4\n"
    "test_weeks = 8\n"
    'test_period = "UNTOUCHED_UNTIL_FINAL_RUN"\n'
    'selection = "ON_VALIDATION_ONLY"\n'
    'baseline = "SEASONAL_NAIVE_LATEST_ELIGIBLE_DAY"\n'
    'metric = "MAE"\n'
    'reported = "OVERALL_AND_BY_IS_CONSUMPTION_BESIDE_BASELINE"\n'
)
MISSING = DECLARED.replace('reported = "OVERALL_AND_BY_IS_CONSUMPTION_BESIDE_BASELINE"\n', "")
WRONG = DECLARED.replace('split = "BY_TIME"', "split = 1")
BREACHES = [
    pytest.param('split = "BY_TIME"', 'split = "RANDOM"', "the data is split by time", id="split"),
    pytest.param(
        'shuffle = "NEVER"', 'shuffle = "ALWAYS"', "the split is never shuffled", id="shuffle"
    ),
    pytest.param(
        "validation_weeks = 4",
        "validation_weeks = 2",
        "validation is the 4 weeks before test",
        id="validation",
    ),
    pytest.param("test_weeks = 8", "test_weeks = 2", "test is the final 8 weeks", id="test"),
    pytest.param(
        'test_period = "UNTOUCHED_UNTIL_FINAL_RUN"',
        'test_period = "USED_FOR_TUNING"',
        "the test period is untouched until the final run",
        id="touched",
    ),
    pytest.param(
        'selection = "ON_VALIDATION_ONLY"',
        'selection = "ON_TEST"',
        "the model is chosen on validation, never on test",
        id="selection",
    ),
    pytest.param(
        'baseline = "SEASONAL_NAIVE_LATEST_ELIGIBLE_DAY"',
        'baseline = "FIXED_PREVIOUS_DAY"',
        "the baseline is seasonal naive from the latest eligible day",
        id="baseline",
    ),
    pytest.param('metric = "MAE"', 'metric = "R2"', "the metric is MAE", id="metric"),
    pytest.param(
        'reported = "OVERALL_AND_BY_IS_CONSUMPTION_BESIDE_BASELINE"',
        'reported = "OVERALL_ONLY"',
        "MAE is reported overall and by is_consumption beside the baseline",
        id="reported",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = temporal_split.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ml_003_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.13: the gate exits non-zero when the split would be shuffled."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('shuffle = "NEVER"', 'shuffle = "RANDOM"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the split is never shuffled" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ml_003_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """E.13: every rule of runs.temporal_split fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_temporal_split_gate_runs_in_ci() -> None:
    """E.13: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_split_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """E.13: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
