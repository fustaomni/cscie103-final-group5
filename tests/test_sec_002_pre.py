# tests/test_sec_002_pre.py
"""County row-filter deployment precondition is gated before merge (D.17, SEC-002).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import row_filter
from check_all import GATES, selected
from row_filter import FILTER

GATE = ("scripts/row_filter.py",)
BODY = "sql/county_filter.sql"
APPROVED = "RETURN is_account_group_member('harju_readers') AND county = 0\n"
DECLARED = (
    'contract = "row-filter/v1"\n'
    'function = "county_filter"\n'
    'parameter_type = "INT"\n'
    'column = "county"\n'
    'column_type = "INT"\n'
    'tables = ["report_published"]\n'
    f'body = "{BODY}"\n'
    f'version = "{hashlib.sha256(APPROVED.encode()).hexdigest()}"\n'
)
MISSING = DECLARED.replace('function = "county_filter"\n', "")
WRONG = DECLARED.replace('["report_published"]', '"report_published"')
BREACHES = [
    pytest.param(
        'parameter_type = "INT"',
        'parameter_type = "STRING"',
        "county_filter takes STRING but county is INT",
        id="parameter-type",
    ),
    pytest.param(
        'column = "county"',
        'column = "is_business"',
        "report_published is filtered on is_business, not county",
        id="column",
    ),
    pytest.param(
        '["report_published"]',
        '["fact_energy_hourly"]',
        "report_published carries no row filter",
        id="unfiltered",
    ),
]


def _repo(root: Path, declared: str | None, body: str) -> Path:
    (root / "sql").mkdir(parents=True)
    (root / BODY).write_text(body, encoding="utf-8")
    if declared is not None:
        (root / "contracts").mkdir()
        (root / FILTER).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = row_filter.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_sec_002_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.17: the gate exits non-zero when the filter body changes under the approved version."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED, APPROVED), capsys)
    assert code == 0, said
    widened = APPROVED.replace(" AND county = 0", "")
    code, said = _gated(_repo(tmp_path / "broken", DECLARED, widened), capsys)
    assert code != 0, said
    assert "the row filter changed without a new contract version" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_sec_002_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """D.17: every rule of runs.row_filter fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after), APPROVED), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_row_filter_gate_runs_in_ci() -> None:
    """D.17: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_row_filter_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.17: a row-filter declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text, APPROVED), capsys)
    assert code != 0, said
    assert FILTER in said, said
