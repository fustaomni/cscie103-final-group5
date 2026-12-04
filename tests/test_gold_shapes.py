# tests/test_gold_shapes.py
"""Check the declared shape of the gold fact in contracts/gold-shapes.toml (B.1).

The file declares fact_energy_hourly: its grain, MERGE key, columns, measures with their
aggregation rules, and the two tables that share its grain. It also declares the table built
from the fact for a new use (B.10), and records the decisions behind the shape and any point
that is still open.

The tests read the declaration and check that its parts agree with one another, and that the
tables the pipeline creates have the declared columns. They create no table and run no query.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Literal

from contract_base import Contract, from_document
from nonvacuous import nonempty
from prosumers_pipeline.gold.tables import EXTENSION, FACT, GOLD_CONTRACT, statements

ROOT = Path(__file__).resolve().parent.parent
SHAPES = ROOT / "contracts" / "gold-shapes.toml"
# The segment columns of the grain, as plan step B.1 names them. The test reads the hour
# column's name from the file.
SEGMENT = ("county", "is_business", "product_type", "is_consumption")
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

Basis = Literal["plan", "profile", "team"]


class _Column(Contract):
    name: str
    type: str
    role: Literal["key", "attribute", "audit", "lineage"]
    basis: Basis
    definition: str


class _Measure(Contract):
    name: str
    type: str
    unit: str
    additive: bool
    aggregation: Literal["sum", "one_per_hour", "one_per_day"]
    basis: Basis
    rule_basis: Basis
    rule: str


class _Derived(Contract):
    name: str
    stored: bool
    rule: str


class _Fact(Contract):
    name: str
    sources: tuple[str, ...]
    grain: tuple[str, ...]
    merge_key: tuple[str, ...]
    hour: str
    not_null: tuple[str, ...]
    columns: tuple[_Column, ...] = ()
    measures: tuple[_Measure, ...] = ()
    derived: tuple[_Derived, ...] = ()


class _Extension(Contract):
    name: str
    source: str
    basis: Basis
    purpose: str
    grain: tuple[str, ...]
    merge_key: tuple[str, ...]
    hour: str
    not_null: tuple[str, ...]
    columns: tuple[_Column, ...] = ()
    measures: tuple[_Measure, ...] = ()


class _Shared(Contract):
    name: str
    hour: str
    key: tuple[str, ...]


class _Undecided(Contract):
    ref: str
    decides: str
    affects: tuple[str, ...]
    question: str


class _Decided(Contract):
    ref: str
    decided_by: str
    on: str
    affects: tuple[str, ...]
    decision: str


class _Shapes(Contract):
    contract: str
    status: Literal["proposed", "agreed"]
    fact: _Fact
    extensions: tuple[_Extension, ...] = ()
    shares_grain: tuple[_Shared, ...] = ()
    undecided: tuple[_Undecided, ...] = ()
    decided: tuple[_Decided, ...] = ()


def test_the_gold_fact_declares_its_grain_measures_and_merge_key() -> None:
    """Check the fact's grain, MERGE key, columns, measure rules, shared keys, and status."""
    assert SHAPES.is_file(), SHAPES
    shapes = from_document(_Shapes, tomllib.loads(SHAPES.read_text(encoding="utf-8")))
    fact = shapes.fact
    assert fact.name == "fact_energy_hourly", fact.name
    nonempty(fact.sources)

    # The grain is the plan's four segment columns followed by one hour column, and the
    # MERGE key equals the grain.
    grain = nonempty(fact.grain)
    assert fact.hour not in SEGMENT, fact.hour
    assert grain == (*SEGMENT, fact.hour), grain
    assert fact.merge_key == grain, fact.merge_key

    # Every column and measure name is declared once, and the key columns are the grain.
    columns = nonempty(fact.columns)
    measures = nonempty(fact.measures)
    names = [one.name for one in columns] + [one.name for one in measures]
    assert len(set(names)) == len(names), names
    keys = tuple(one.name for one in columns if one.role == "key")
    assert keys == grain, keys
    assert set(grain) <= set(fact.not_null) <= set(names), fact.not_null

    # A measure is aggregated by SUM exactly when it is additive, and each has a unit.
    summed = nonempty(one.name for one in measures if one.aggregation == "sum")
    additive = nonempty(one.name for one in measures if one.additive)
    assert summed == additive, (summed, additive)
    unitless = [one.name for one in measures if not one.unit]
    assert unitless == [], unitless

    # A derived measure is computed in queries, so it is not a stored column.
    stored = [one.name for one in nonempty(fact.derived) if one.stored or one.name in names]
    assert stored == [], stored

    # predictions and report_published use the same segment columns followed by one hour column.
    shared = nonempty(shapes.shares_grain)
    assert sorted(one.name for one in shared) == ["predictions", "report_published"], shared
    unaligned = [one.name for one in shared if one.key != (*SEGMENT, one.hour)]
    assert unaligned == [], unaligned

    # Open and decided points name declared columns, and every decision carries its date.
    open_names = [name for one in shapes.undecided for name in one.affects]
    decided_names = [name for one in shapes.decided for name in one.affects]
    unknown = [name for name in (*open_names, *decided_names) if name not in names]
    assert unknown == [], unknown
    undated = [one.ref for one in shapes.decided if not ISO_DATE.fullmatch(one.on)]
    assert undated == [], undated

    # The status is "proposed" while any point is open, and "agreed" needs decisions on record.
    assert (shapes.status == "proposed") == bool(shapes.undecided), shapes.status
    assert shapes.status == "proposed" or shapes.decided, "agreed with no decision on record"


def test_the_extension_is_built_from_the_fact_at_a_coarser_grain() -> None:
    """Check gold_energy_price_hourly (B.10): its grain, its key, and its two measures."""
    shapes = from_document(_Shapes, tomllib.loads(SHAPES.read_text(encoding="utf-8")))
    assert [one.name for one in nonempty(shapes.extensions)] == [EXTENSION], shapes.extensions
    extension, fact = shapes.extensions[0], shapes.fact
    assert extension.source == fact.name == FACT, extension.source
    # The grain is the fact's grain with the segment columns it sums over left out.
    assert extension.hour == fact.hour, extension.hour
    assert set(extension.grain) < set(fact.grain), extension.grain
    assert extension.merge_key == extension.grain, extension.merge_key
    keys = tuple(one.name for one in nonempty(extension.columns) if one.role == "key")
    assert keys == extension.grain == extension.not_null, keys
    # Every measure is a measure of the fact, with the fact's type, unit and aggregation.
    of_fact = {one.name: one for one in nonempty(fact.measures)}
    for measure in nonempty(extension.measures):
        declared = of_fact[measure.name]
        assert (measure.type, measure.unit, measure.aggregation, measure.additive) == (
            declared.type,
            declared.unit,
            declared.aggregation,
            declared.additive,
        ), measure
    assert [one.name for one in extension.measures if one.additive] == ["energy_kwh"]


def test_the_gold_tables_are_created_with_the_declared_columns() -> None:
    """Check that the pipeline's DDL and its contract version are those of the declaration."""
    shapes = from_document(_Shapes, tomllib.loads(SHAPES.read_text(encoding="utf-8")))
    assert shapes.contract == GOLD_CONTRACT, (shapes.contract, GOLD_CONTRACT)
    creates, _ = statements()
    extension = shapes.extensions[0]
    declared = {
        shapes.fact.name: {one.name: one.type for one in shapes.fact.columns}
        | {one.name: one.type for one in shapes.fact.measures},
        extension.name: {one.name: one.type for one in extension.columns}
        | {one.name: one.type for one in extension.measures},
    }
    for table, columns in nonempty(tuple(declared.items())):
        create = next(one for one in nonempty(creates) if f" {table} (" in one)
        lines = [line.strip() for line in create.splitlines()[1:]]
        created = {line.split()[0]: line.split()[1] for line in lines if " COMMENT " in line}
        assert created == dict(nonempty(tuple(columns.items()))), (table, created)
