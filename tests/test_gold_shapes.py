# tests/test_gold_shapes.py
"""Check the declared shape of the gold fact in contracts/gold-shapes.toml (B.1).

The file declares fact_energy_hourly: its grain, MERGE key, columns, measures with their
aggregation rules, and the two tables that share its grain. It also lists the points that
are still undecided.

This test reads the declaration and checks that its parts agree with one another.
It creates no table and runs no query.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Literal

from contract_base import Contract, from_document
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
SHAPES = ROOT / "contracts" / "gold-shapes.toml"
# The segment columns of the grain, as plan step B.1 names them. The hour column's name is
# still undecided, so the test reads it from the file.
SEGMENT = ("county", "is_business", "product_type", "is_consumption")

Basis = Literal["plan", "profile", "proposed"]


class _Column(Contract):
    name: str
    type: str
    role: Literal["key", "attribute", "audit", "lineage"]
    basis: Basis
    definition: str
    proposed: str = ""


class _Measure(Contract):
    name: str
    type: str
    unit: str
    additive: bool
    aggregation: Literal["sum", "one_per_hour", "one_per_day"]
    basis: Basis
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


class _Shared(Contract):
    name: str
    hour: str
    key: tuple[str, ...]


class _Undecided(Contract):
    ref: str
    decides: str
    affects: tuple[str, ...]
    question: str


class _Shapes(Contract):
    contract: str
    status: Literal["proposed", "agreed"]
    fact: _Fact
    shares_grain: tuple[_Shared, ...] = ()
    undecided: tuple[_Undecided, ...] = ()


def test_the_gold_fact_declares_its_grain_measures_and_merge_key() -> None:
    """Check the fact's grain, MERGE key, columns, measure rules, and shared keys."""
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

    # Open points name declared columns, every column with a proposal note is named by one,
    # and the status is "proposed" while any remain.
    affected = [name for one in shapes.undecided for name in one.affects]
    unknown = [name for name in affected if name not in names]
    assert unknown == [], unknown
    unlisted = [one.name for one in columns if one.proposed and one.name not in affected]
    assert unlisted == [], unlisted
    assert (shapes.status == "proposed") == bool(shapes.undecided), shapes.status
