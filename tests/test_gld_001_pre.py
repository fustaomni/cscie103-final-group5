# tests/test_gld_001_pre.py
"""The canonical hourly fact grain is gated before merge (B.36, GLD-001).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import canonical_grain
from canonical_grain import DECLARATION
from check_all import GATES, selected

GATE = ("scripts/canonical_grain.py",)
DECLARED = (
    'contract = "canonical-grain/v1"\n'
    'fact_table = "fact_energy_hourly"\n'
    'grain = ["county", "is_business", "product_type", "is_consumption", "datetime"]\n'
    'grain_unit = "HOUR"\n'
    'foreign_keys = ["dim_county", "dim_product", "dim_date"]\n'
    'key_constraints = "INFORMATIONAL_PROVEN_BY_QUERY"\n'
    'duplicate_keys = "ZERO"\n'
    'orphan_keys = "ZERO"\n'
    'energy = "SUMMED_OVER_ELIGIBLE_SEGMENTS_AND_HOURS"\n'
    'merge_target = "ONLY_GOLD_MERGE_TARGET"\n'
)
MISSING = DECLARED.replace('merge_target = "ONLY_GOLD_MERGE_TARGET"\n', "")
WRONG = DECLARED.replace('grain_unit = "HOUR"', "grain_unit = 1")
BREACHES = [
    pytest.param(
        '"fact_energy_hourly"',
        '"fact_energy_daily"',
        "the canonical fact is fact_energy_hourly",
        id="table",
    ),
    pytest.param(
        '"is_consumption", "datetime"]',
        '"is_consumption"]',
        "the grain is county, is_business, product_type, is_consumption, datetime",
        id="keys",
    ),
    pytest.param(
        'grain_unit = "HOUR"',
        'grain_unit = "DAY"',
        "the grain is one row per hour",
        id="unit",
    ),
    pytest.param(
        '"dim_product", "dim_date"]',
        '"dim_product"]',
        "the fact keys to dim_county, dim_product and dim_date",
        id="fks",
    ),
    pytest.param(
        '"INFORMATIONAL_PROVEN_BY_QUERY"',
        '"TRUSTED_AS_ENFORCED"',
        "informational keys are proven by query, never trusted as enforced",
        id="constraints",
    ),
    pytest.param(
        'duplicate_keys = "ZERO"',
        'duplicate_keys = "ALLOWED"',
        "the fact holds zero duplicate grain keys",
        id="duplicates",
    ),
    pytest.param(
        'orphan_keys = "ZERO"',
        'orphan_keys = "ALLOWED"',
        "the fact holds zero orphan foreign keys",
        id="orphans",
    ),
    pytest.param(
        '"SUMMED_OVER_ELIGIBLE_SEGMENTS_AND_HOURS"',
        '"SUMMED_OVER_ALL_ROWS"',
        "energy is summed over eligible segments and hours",
        id="energy",
    ),
    pytest.param(
        '"ONLY_GOLD_MERGE_TARGET"',
        '"ONE_OF_SEVERAL"',
        "the fact is the only gold MERGE target",
        id="merge",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = canonical_grain.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_gld_001_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.36: the gate exits non-zero when duplicate grain keys would be allowed."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('duplicate_keys = "ZERO"', 'duplicate_keys = "ALLOWED"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the fact holds zero duplicate grain keys" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_gld_001_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.36: every rule of runs.canonical_grain fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_canonical_grain_gate_runs_in_ci() -> None:
    """B.36: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_grain_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.36: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
