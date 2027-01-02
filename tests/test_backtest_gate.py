# tests/test_backtest_gate.py
"""The forecast backtest is bounded and labelled before merge (F.294).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import backtest_gate
from backtest_gate import DECLARATION
from check_all import GATES, selected

GATE = ("scripts/backtest_gate.py",)
DECLARED = (
    'contract = "backtest/v1"\n'
    'window = "CHAMPION_TEST_WINDOW"\n'
    "origins = 14\n"
    'order = "BACKWARD_FROM_TEST_END"\n'
    'model = "CHAMPION"\n'
    'features = "AS_OF_CUTOFF_BLOCK"\n'
    'batch_prefix = "backtest-"\n'
    'write = "INSERT_ONLY_ONCE_PER_KEY"\n'
    'live_forecasts = "NEVER_OVERWRITTEN"\n'
)
MISSING = DECLARED.replace('live_forecasts = "NEVER_OVERWRITTEN"\n', "")
WRONG = DECLARED.replace("origins = 14", 'origins = "many"')
BREACHES = [
    pytest.param(
        'window = "CHAMPION_TEST_WINDOW"',
        'window = "TRAINING_WINDOW"',
        "the backtest stays inside the Champion's test window",
        id="window",
    ),
    pytest.param(
        "origins = 14", "origins = 56", "a backtest declares at most 20 origins", id="origins"
    ),
    pytest.param(
        'order = "BACKWARD_FROM_TEST_END"',
        'order = "FORWARD_FROM_TRAIN_END"',
        "backtest origins are taken backward from the test end",
        id="order",
    ),
    pytest.param(
        'model = "CHAMPION"',
        'model = "CHALLENGER"',
        "the Champion alone scores the backtest",
        id="model",
    ),
    pytest.param(
        'features = "AS_OF_CUTOFF_BLOCK"',
        'features = "LATEST_SILVER"',
        "a backtest reads features as of each origin's cutoff block",
        id="features",
    ),
    pytest.param(
        'batch_prefix = "backtest-"',
        'batch_prefix = "run-"',
        "a backtest forecast is labelled apart from live forecasts",
        id="label",
    ),
    pytest.param(
        'write = "INSERT_ONLY_ONCE_PER_KEY"',
        'write = "OVERWRITE"',
        "a backtest writes each key once, insert-only",
        id="write",
    ),
    pytest.param(
        'live_forecasts = "NEVER_OVERWRITTEN"',
        'live_forecasts = "REPLACED"',
        "a backtest never overwrites a live forecast",
        id="live",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = backtest_gate.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_backtest_outside_the_champion_test_window_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.294: the declared backtest passes, and one reaching into training is refused."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('window = "CHAMPION_TEST_WINDOW"', 'window = "TRAINING_WINDOW"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the backtest stays inside the Champion's test window" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_backtest_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.294: every rule of runs.backtest fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_backtest_gate_runs_in_ci() -> None:
    """F.294: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_backtest_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.294: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
