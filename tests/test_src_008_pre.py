# tests/test_src_008_pre.py
"""Material join declarations are gated before merge (C.19, SRC-008).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import material_joins
from check_all import GATES, selected
from material_joins import JOINS

GATE = ("scripts/material_joins.py",)
PRICES = (
    '[[joins]]\nname = "prices"\ntype = "left"\nunmatched = "retain"\n'
    'row_count = "original"\nunmatched_limit = 0\ngrain = ["data_block_id", "county"]\n'
)
WEATHER = (
    '[[joins]]\nname = "weather"\ntype = "inner"\nunmatched = "exclude"\n'
    'row_count = "retained_plus_excluded"\nunmatched_limit = 10\ngrain = ["data_block_id"]\n'
)
DECLARED = 'contract = "material-joins/v1"\n' + PRICES + WEATHER
MISSING = DECLARED.replace('type = "inner"\n', "")
WRONG = DECLARED.replace("unmatched_limit = 10", 'unmatched_limit = "10"')
BREACHES = [
    pytest.param(
        'type = "inner"',
        'type = "outer"',
        "weather declares an outer join, not left or inner",
        id="type",
    ),
    pytest.param(
        'unmatched = "exclude"',
        'unmatched = "drop"',
        "weather declares unmatched policy drop, not retain, quarantine or exclude",
        id="unmatched",
    ),
    pytest.param(
        'row_count = "retained_plus_excluded"',
        'row_count = "original"',
        "weather is an inner join, so its rows total retained_plus_excluded, not original",
        id="row-count",
    ),
]


def _repo(root: Path, joins: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if joins is not None:
        (root / JOINS).write_text(joins, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = material_joins.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_src_008_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """C.19: the gate exits non-zero when the prices join tolerates unmatched keys, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace("unmatched_limit = 0", "unmatched_limit = 3")
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "prices allows 3 unmatched keys, not 0" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_src_008_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """C.19: every rule of runs.material_joins fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_material_joins_gate_runs_in_ci() -> None:
    """C.19: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_material_joins_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """C.19: a join declaration that cannot be validated is refused, naming it; never passed."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert JOINS in said, said
