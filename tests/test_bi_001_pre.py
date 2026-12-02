# tests/test_bi_001_pre.py
"""The dashboard dataset contract is gated before merge (D.19, BI-001).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import dashboard_datasets
from check_all import GATES, selected
from dashboard_datasets import DECLARATION

GATE = ("scripts/dashboard_datasets.py",)
DECLARED = (
    'contract = "dashboard-datasets/v1"\n'
    'reads = "REPORT_PUBLISHED_ONLY"\n'
    'queries = "SAVED_SQL"\n'
    'columns = "EXPLICIT"\n'
    'parameters = ["date", "county"]\n'
    'shows = ["batch_id", "model_version"]\n'
    'forecasts_from = "SCORING_TASK"\n'
    "charts = 6\n"
)
MISSING = DECLARED.replace('forecasts_from = "SCORING_TASK"\n', "")
WRONG = DECLARED.replace("charts = 6", 'charts = "six"')
BREACHES = [
    pytest.param(
        '"REPORT_PUBLISHED_ONLY"',
        '"GOLD_TABLES"',
        "every dataset reads only report_published",
        id="reads",
    ),
    pytest.param(
        '"SAVED_SQL"',
        '"INLINE_SQL"',
        "every dataset is a saved SQL query",
        id="queries",
    ),
    pytest.param(
        '"EXPLICIT"',
        '"SELECT_STAR"',
        "every dataset names its columns explicitly",
        id="columns",
    ),
    pytest.param(
        '["date", "county"]',
        '["date"]',
        "date and county are dataset parameters",
        id="parameters",
    ),
    pytest.param(
        '["batch_id", "model_version"]',
        '["batch_id"]',
        "every dataset shows batch_id and model_version",
        id="shows",
    ),
    pytest.param(
        '"SCORING_TASK"',
        '"NOTEBOOK"',
        "forecasts come only from the daily scoring task",
        id="forecasts",
    ),
    pytest.param(
        "charts = 6",
        "charts = 5",
        "the dashboard has exactly the six named charts",
        id="charts",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = dashboard_datasets.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_bi_001_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.19: the gate exits non-zero when a dataset reads anything but report_published."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"REPORT_PUBLISHED_ONLY"', '"GOLD_TABLES"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "every dataset reads only report_published" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_bi_001_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """D.19: every rule of runs.dashboard_datasets fires on its own breach, through the gate."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_dashboard_datasets_gate_runs_in_ci() -> None:
    """D.19: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_dashboard_datasets_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.19: a dataset declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
