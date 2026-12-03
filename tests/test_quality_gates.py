# tests/test_quality_gates.py
"""Bad rows are quarantined and a direct invalid insert fails (B.7)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from prosumers_pipeline.quality import gates

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "contracts" / "schemas" / "silver.toml"
WHEN = datetime(2026, 12, 1, tzinfo=UTC)
GOOD: dict[str, Any] = {
    "county": 0,
    "is_business": 0,
    "product_type": 1,
    "is_consumption": 1,
    "hour_local": "2023-05-01 00:00",
    "target": 1.5,
    "data_block_id": 2,
}


def _rules() -> gates.Rules:
    return gates.rules_for(SCHEMA, "silver_train")


def test_a_bad_row_is_quarantined_and_a_direct_invalid_insert_fails() -> None:
    """B.7: the pipeline quarantines a bad row with an alert; the table rejects a bad insert."""
    rules = _rules()
    bad = {**GOOD, "is_business": 2}
    routed = gates.route(rules, (GOOD, bad), source="train.csv", when=WHEN)
    assert routed.silver == (GOOD,)
    assert routed.quarantine[0]["rule"] == "flags_are_0_or_1"
    assert routed.quarantine[0]["source"] == "train.csv"
    assert routed.alerts == ("silver_train: row quarantined for flags_are_0_or_1",)
    table: list[gates.Row] = []
    with pytest.raises(gates.ConstraintViolationError, match="target_is_not_negative"):
        gates.insert(rules, table, {**GOOD, "target": -1.0})
    assert table == []


def test_a_row_missing_a_required_column_is_rejected_as_not_null() -> None:
    """B.7: a NOT NULL column left empty is rejected by the table, not defaulted."""
    table: list[gates.Row] = []
    partial = {name: value for name, value in GOOD.items() if name != "data_block_id"}
    with pytest.raises(gates.ConstraintViolationError, match="data_block_id_is_not_null"):
        gates.insert(_rules(), table, partial)
    assert table == []


def test_a_valid_row_and_a_null_target_land() -> None:
    """B.7: rows meeting every rule are written, including a target the schema lets be null."""
    table: list[gates.Row] = []
    gates.insert(_rules(), table, GOOD)
    gates.insert(_rules(), table, {**GOOD, "target": None})
    assert table == [GOOD, {**GOOD, "target": None}]


def test_the_schema_declares_exactly_the_checks_coded() -> None:
    """B.7: the committed schema and the coded predicates name the same CHECK rules."""
    assert _rules().checks == tuple(gates.CHECKS)


def test_a_check_with_no_predicate_is_refused(tmp_path: Path) -> None:
    """B.7: a schema declaring a check the gate cannot evaluate fails closed."""
    schema = tmp_path / "silver.toml"
    schema.write_text(
        "[tables.t]\nbusiness_key = []\ncolumns = []\n"
        'checks = [{ name = "made_up", expression = "1 = 1" }]\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="made_up"):
        gates.rules_for(schema, "t")
