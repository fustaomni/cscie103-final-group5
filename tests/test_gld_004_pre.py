# tests/test_gld_004_pre.py
"""The extended gold energy-price data product is gated before merge (B.39, GLD-004).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import extended_gold
from check_all import GATES, selected
from extended_gold import DECLARATION

GATE = ("scripts/extended_gold.py",)
DECLARED = (
    'contract = "extended-gold/v1"\n'
    'table = "gold_energy_price_hourly"\n'
    'grain = "COUNTY_X_HOUR"\n'
    'energy = "SUM_OVER_SEGMENTS"\n'
    'price = "THE_HOURS_ONE_PRICE"\n'
    'built_from = "EXISTING_GOLD_FACT_AND_SILVER_PRICES"\n'
    'row_filter = "SAME_COUNTY_ROW_FILTER"\n'
    'grants = "SAME_TWO_GROUP_GRANTS"\n'
    'change_scope = "ITS_TABLE_CODE_AND_ONE_JOB_TASK"\n'
    'existing_fingerprints = "UNCHANGED_ON_NEXT_RUN"\n'
    'chart = "ADDED_WITHOUT_EDITING_OTHER_DATASETS"\n'
)
MISSING = DECLARED.replace('chart = "ADDED_WITHOUT_EDITING_OTHER_DATASETS"\n', "")
WRONG = DECLARED.replace('grants = "SAME_TWO_GROUP_GRANTS"', "grants = 1")
BREACHES = [
    pytest.param(
        '"gold_energy_price_hourly"',
        '"gold_energy_price_daily"',
        "the extension is the one table gold_energy_price_hourly",
        id="table",
    ),
    pytest.param('"COUNTY_X_HOUR"', '"COUNTY_X_DAY"', "its grain is county x hour", id="grain"),
    pytest.param(
        '"SUM_OVER_SEGMENTS"', '"AVG_OVER_SEGMENTS"', "energy is summed over segments", id="energy"
    ),
    pytest.param(
        '"THE_HOURS_ONE_PRICE"',
        '"PRICE_PER_SEGMENT_ROW"',
        "each hour carries that hour's one price",
        id="price",
    ),
    pytest.param(
        '"EXISTING_GOLD_FACT_AND_SILVER_PRICES"',
        '"RAW_BRONZE"',
        "it is built only from the existing gold fact and silver prices",
        id="sources",
    ),
    pytest.param(
        '"SAME_COUNTY_ROW_FILTER"',
        '"NO_ROW_FILTER"',
        "it keeps the same county row filter",
        id="row-filter",
    ),
    pytest.param(
        '"SAME_TWO_GROUP_GRANTS"',
        '"NEW_GROUP_GRANT"',
        "it keeps the same two group grants",
        id="grants",
    ),
    pytest.param(
        '"ITS_TABLE_CODE_AND_ONE_JOB_TASK"',
        '"EDITS_EXISTING_TABLES"',
        "the change adds only its table's code and one job task",
        id="scope",
    ),
    pytest.param(
        '"UNCHANGED_ON_NEXT_RUN"',
        '"MAY_CHANGE"',
        "existing tables' content fingerprints do not change on the next run",
        id="fingerprints",
    ),
    pytest.param(
        '"ADDED_WITHOUT_EDITING_OTHER_DATASETS"',
        '"EDITS_OTHER_DATASETS"',
        "its chart is added without editing other datasets",
        id="chart",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = extended_gold.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_gld_004_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.39: the gate exits non-zero when the extension would open a new access path."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"SAME_TWO_GROUP_GRANTS"', '"NEW_GROUP_GRANT"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "it keeps the same two group grants" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_gld_004_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.39: every rule of runs.extended_gold fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_extended_gold_gate_runs_in_ci() -> None:
    """B.39: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_extension_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.39: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
