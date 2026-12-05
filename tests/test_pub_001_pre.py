# tests/test_pub_001_pre.py
"""B.41: the full outer reporting grain and its statuses (PUB-001) are gated before merge.

report_published is the fact FULL OUTER JOIN the predictions on the observation key only;
every row carries MATCHED, PENDING_ACTUAL or NO_FORECAST; an error is reported only on MATCHED
rows; and a snapshot holds one publication_id. Every proof drives the gate's real entry point.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import report_grain
from check_all import GATES, selected
from report_grain import DECLARATION

GATE = ("scripts/report_grain.py",)
DECLARED = (
    'contract = "report-grain/v1"\n'
    'join = "full outer"\n'
    'key = ["county", "is_business", "product_type", "is_consumption", "datetime"]\n'
    'statuses = ["MATCHED", "PENDING_ACTUAL", "NO_FORECAST"]\n'
    'error_on = "MATCHED"\n'
    "publications_per_snapshot = 1\n"
)
MISSING = DECLARED.replace('error_on = "MATCHED"\n', "")
WRONG = DECLARED.replace("publications_per_snapshot = 1", 'publications_per_snapshot = "one"')
BREACHES = [
    pytest.param('join = "full outer"', 'join = "inner"', "full outer join", id="join"),
    pytest.param(
        '"is_consumption", "datetime"]',
        '"is_consumption"]',
        "including datetime",
        id="key",
    ),
    pytest.param(
        '"PENDING_ACTUAL", "NO_FORECAST"]',
        '"PENDING_ACTUAL"]',
        "including NO_FORECAST",
        id="status",
    ),
    pytest.param('error_on = "MATCHED"', 'error_on = "ALL"', "only on MATCHED rows", id="error"),
    pytest.param(
        "publications_per_snapshot = 1",
        "publications_per_snapshot = 2",
        "exactly one publication_id",
        id="publication",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = report_grain.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_pub_001_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.41: the gate exits non-zero when report_published would drop unmatched rows."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('join = "full outer"', 'join = "inner"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "full outer join" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_pub_001_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.41: every rule of runs.report_grain fires on its own breach."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_report_grain_gate_runs_in_ci() -> None:
    """B.41: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_report_grain_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.41: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
