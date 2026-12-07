# src/prosumers_pipeline/gold/tags.py
"""Governed tags on every gold, predictions and report_published table (D.11).

contracts/governed-tags.toml declares each governed tag, its allowed values and the value
every published table carries; the installed package cannot read the repository's contracts,
so the same declaration is carried here and the proof holds the two equal. The run sets the
tags where the catalog keeps them (Unity Catalog); a local Delta table carries none.
"""

from __future__ import annotations

from pyspark.sql import SparkSession

from prosumers_pipeline.gold.tables import (
    DIM_COUNTY,
    DIM_DATE,
    DIM_PRODUCT_TYPE,
    EXTENSION,
    FACT,
    PREDICTIONS,
    REPORT_PUBLISHED,
)
from prosumers_pipeline.runtime import Names

SENSITIVITY = "sensitivity"
COUNTY_SCOPED = "county_scoped"
ALLOWED: dict[str, tuple[str, ...]] = {
    SENSITIVITY: ("public", "internal", "confidential", "restricted"),
    COUNTY_SCOPED: ("true", "false"),
}
# PER COUNTY OR NOT: the rows a county-scoped reader may see only for its own county.
SCOPED = {SENSITIVITY: "confidential", COUNTY_SCOPED: "true"}
REFERENCE = {SENSITIVITY: "internal", COUNTY_SCOPED: "false"}
TAGS: dict[str, dict[str, str]] = {
    FACT: SCOPED,
    DIM_COUNTY: REFERENCE,
    DIM_PRODUCT_TYPE: REFERENCE,
    DIM_DATE: REFERENCE,
    REPORT_PUBLISHED: SCOPED,
    EXTENSION: SCOPED,
    PREDICTIONS: SCOPED,
}


def tag_statements(names: Names) -> tuple[str, ...]:
    """One ALTER TABLE ... SET TAGS per published table, each with every governed tag."""
    return tuple(
        f"ALTER TABLE {names.table(table)} SET TAGS ({_pairs(tags)})"
        for table, tags in TAGS.items()
    )


def _pairs(tags: dict[str, str]) -> str:
    return ", ".join(f"'{key}' = '{value}'" for key, value in tags.items())


def apply_tags(spark: SparkSession, names: Names) -> None:
    """Set every governed tag on every published table; setting a tag again changes nothing."""
    for statement in tag_statements(names):
        spark.sql(statement)
