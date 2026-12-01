# tests/test_sec_010_pre.py
"""Replacing the row-filter function keeps owner, grants and rows (D.25, SEC-010).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import filter_replacement
from check_all import GATES, selected
from filter_replacement import REPLACEMENT

GATE = ("scripts/filter_replacement.py",)
DECLARED = (
    'contract = "filter-replacement/v1"\n'
    'function = "county_filter"\n'
    'owner_before = "sp_daily_pipeline"\n'
    'owner_after = "sp_daily_pipeline"\n'
    "grants_reapplied = true\n"
    'tables = ["report_published", "consumption_silver", "consumption_gold"]\n'
    'reran = ["a", "b", "c", "k", "l"]\n'
    "[rows_before]\n"
    "harju_reader = 10\n"
    "other_counties_reader = 20\n"
    "[rows_after]\n"
    "harju_reader = 10\n"
    "other_counties_reader = 20\n"
)
MISSING = DECLARED.replace('owner_before = "sp_daily_pipeline"\n', "")
WRONG = DECLARED.replace("grants_reapplied = true", 'grants_reapplied = "yes"')
BREACHES = [
    pytest.param(
        'owner_after = "sp_daily_pipeline"',
        'owner_after = "data_engineers"',
        "the function's owner changed from sp_daily_pipeline to data_engineers",
        id="owner",
    ),
    pytest.param(
        "grants_reapplied = true",
        "grants_reapplied = false",
        "the replaced function's grants were not re-applied",
        id="grants",
    ),
    pytest.param(
        ', "consumption_gold"]',
        "]",
        "the row filter is on 2 tables after the replacement, not all three",
        id="tables",
    ),
    pytest.param(
        '"k", ',
        "",
        "test k was not rerun after the replacement",
        id="rerun",
    ),
]


def _repo(root: Path, replacement: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if replacement is not None:
        (root / REPLACEMENT).write_text(replacement, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = filter_replacement.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_sec_010_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.25: the gate exits non-zero when a test user sees more rows after replacement."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace("[rows_after]\nharju_reader = 10", "[rows_after]\nharju_reader = 11")
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "harju_reader sees 11 rows after the replacement, more than 10 before" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_sec_010_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """D.25: every rule of runs.filter_replacement fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_filter_replacement_gate_runs_in_ci() -> None:
    """D.25: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_filter_replacement_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.25: a replacement record that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert REPLACEMENT in said, said
