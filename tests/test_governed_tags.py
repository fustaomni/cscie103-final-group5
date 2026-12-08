# tests/test_governed_tags.py
"""Governed tags classify the project's data (D.11).

contracts/governed-tags.toml declares each governed tag with its allowed values and the value
every published table carries. These proofs hold the run's declaration equal to the contract,
refuse a gold, predictions or report_published table without every governed tag, and check
the gold task sets them where the catalog keeps tags and nowhere else.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.gold import job
from prosumers_pipeline.gold.tables import GOLD_TABLES, PREDICTIONS, REPORT_PUBLISHED
from prosumers_pipeline.gold.tags import ALLOWED, TAGS, apply_tags
from prosumers_pipeline.runtime import Names

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "contracts" / "governed-tags.toml"
NAMES = Names("c", "s")


class _Recorder:
    """A stand-in for the session: it keeps every statement it is given."""

    def __init__(self) -> None:
        self.issued: list[str] = []

    def sql(self, statement: str) -> None:
        self.issued.append(statement)


def test_every_published_table_carries_its_governed_tags() -> None:
    """The contract and the run agree, and no published table goes without a governed tag."""
    declared = tomllib.loads(CONTRACT.read_text(encoding="utf-8"))
    allowed = {tag["key"]: tuple(tag["values"]) for tag in declared["tags"]}
    assigned = {row["table"]: dict(row["tags"]) for row in declared["tables"]}
    assert allowed == ALLOWED, allowed
    assert assigned == TAGS, assigned
    published = {*GOLD_TABLES, PREDICTIONS}
    assert REPORT_PUBLISHED in published, published
    for table in nonempty(sorted(published)):
        carried = TAGS.get(table, {})
        assert set(carried) == set(ALLOWED), (table, carried)
        for key, values in nonempty(ALLOWED.items()):
            assert carried.get(key) in values, (table, key, carried)
    spark = _Recorder()
    apply_tags(cast(SparkSession, spark), NAMES)
    assert len(spark.issued) == len(published), spark.issued
    for table in nonempty(sorted(published)):
        pairs = ", ".join(f"'{key}' = '{value}'" for key, value in TAGS[table].items())
        statement = f"ALTER TABLE {NAMES.table(table)} SET TAGS ({pairs})"
        assert spark.issued.count(statement) == 1, (statement, spark.issued)


@pytest.mark.parametrize("catalog", ["c", None])
def test_the_gold_task_tags_its_tables_only_where_the_catalog_keeps_tags(
    monkeypatch: pytest.MonkeyPatch, catalog: str | None
) -> None:
    """Unity Catalog keeps governed tags; a local Delta schema has none to set."""
    names = Names(catalog, "s")
    known = SimpleNamespace(
        names=names, county_map="/map.json", run_id="42", inject_failure="", repair_count=0
    )
    counts = SimpleNamespace(inserted=0, updated=0, deleted=0)
    tagged: list[Names] = []
    monkeypatch.setattr(job, "session", lambda: object())
    monkeypatch.setattr(job, "settings", lambda: known)
    monkeypatch.setattr(job, "county_names", lambda path: {})
    monkeypatch.setattr(job, "create_gold", lambda spark, names, keys: None)
    monkeypatch.setattr(job, "create_predictions", lambda spark, names: None)
    monkeypatch.setattr(job, "pinned", lambda spark, names, run_id: {})
    monkeypatch.setattr(job, "merge_fact", lambda spark, names, run_id, versions: counts)
    monkeypatch.setattr(job, "write_dimensions", lambda spark, names, counties: None)
    monkeypatch.setattr(job, "log", lambda message: None)
    monkeypatch.setattr(job, "apply_tags", lambda spark, names: tagged.append(names))
    job.main()
    assert tagged == ([names] if catalog is not None else []), tagged
