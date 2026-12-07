# src/prosumers_pipeline/gold/tables.py
"""The gold tables: their definitions, read from ddl.sql, and how a run creates them.

Every statement of ddl.sql names its table bare. Here the run's catalog and schema are put
in front, the tables that are missing are created, and the primary and foreign keys that are
missing are added where the catalog records keys.
"""

from __future__ import annotations

import re
from importlib import resources

from pyspark.sql import SparkSession

from prosumers_pipeline.runtime import Names

FACT = "fact_energy_hourly"
DIM_COUNTY = "dim_county"
DIM_PRODUCT_TYPE = "dim_product_type"
DIM_DATE = "dim_date"
REPORT_PUBLISHED = "report_published"
REPORT_STAGING = "report_staging"
EXTENSION = "gold_energy_price_hourly"
PREDICTIONS = "predictions"
COMPLETENESS = "ops_daily_completeness"
GOLD_TABLES = (FACT, DIM_COUNTY, DIM_PRODUCT_TYPE, DIM_DATE, REPORT_PUBLISHED, EXTENSION)
# The two tables a reader may query.
READER_TABLES = (EXTENSION, REPORT_PUBLISHED)

# The version of contracts/gold-shapes.toml this code writes. report_published records the
# version it was created under, set when the table is created, and publish refuses to write
# when the two differ (B.12).
GOLD_CONTRACT = "gold-shapes/v3"
CONTRACT_PROPERTY = "pipeline.gold_contract"

_NAMED = re.compile(r"(?P<before>TABLE IF NOT EXISTS |ALTER TABLE |REFERENCES )(?P<name>\w+)")
_CONSTRAINT = re.compile(r"ADD CONSTRAINT (?P<name>\w+)")


def statements() -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The CREATE TABLE statements of ddl.sql, then its key constraints, in the file's order."""
    text = resources.files(__package__).joinpath("ddl.sql").read_text(encoding="utf-8")
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("--"))
    every = tuple(one.strip() for one in code.split(";") if one.strip())
    creates = tuple(one for one in every if one.startswith("CREATE TABLE"))
    keys = tuple(one for one in every if one.startswith("ALTER TABLE"))
    return creates, keys


def qualified(statement: str, names: Names) -> str:
    """The statement with each table it names written as catalog.schema.table."""
    return _NAMED.sub(lambda found: found["before"] + names.table(found["name"]), statement)


class GoldContractError(Exception):
    """report_published exists and does not record the gold contract it was created under."""


def create_gold(spark: SparkSession, names: Names, *, keys: bool) -> None:
    """Create whichever gold table is missing, and add whichever key is missing.

    report_staging has the columns of report_published: it is created from the same statement.
    report_published records the contract version of the code that creates it, in the
    statement that creates it. A table that exists without that record was not created by
    this code, and the run stops rather than stamp it. keys is true where the catalog records
    primary and foreign keys (Unity Catalog); a local Delta table has none.
    """
    creates, constraints = statements()
    published = names.table(REPORT_PUBLISHED)
    existed = spark.catalog.tableExists(published)
    stamp = f" TBLPROPERTIES ('{CONTRACT_PROPERTY}' = '{GOLD_CONTRACT}')"
    for create in creates:
        if f" {REPORT_PUBLISHED} " in create:
            # The record is part of the statement that creates the table: one commit.
            spark.sql(qualified(create, names) + stamp)
            staging = create.replace(f" {REPORT_PUBLISHED} ", f" {REPORT_STAGING} ")
            spark.sql(qualified(staging, names))
        else:
            spark.sql(qualified(create, names))
    recorded = {row["key"] for row in spark.sql(f"SHOW TBLPROPERTIES {published}").collect()}
    if existed and CONTRACT_PROPERTY not in recorded:
        raise GoldContractError(
            f"{published} exists without the property {CONTRACT_PROPERTY}: it was not created "
            "under a recorded gold contract"
        )
    if not keys:
        return
    constrained = spark.table(f"`{names.catalog}`.information_schema.table_constraints")
    present = {
        row["constraint_name"]
        for row in constrained.filter(constrained["constraint_schema"] == names.schema).collect()
    }
    for constraint in constraints:
        found = _CONSTRAINT.search(constraint)
        if found is not None and found["name"] not in present:
            spark.sql(qualified(constraint, names))


def create_predictions(spark: SparkSession, names: Names) -> None:
    """Create an empty predictions table when scoring has not created one yet.

    The columns are the ones report_staging reads. The key is the one gold-shapes.toml gives
    predictions: the four segment columns and datetime, the Estonian hour of the forecast.
    The scoring task owns the table; this only lets the report be built before the first score.
    """
    spark.sql(
        f"CREATE TABLE IF NOT EXISTS {names.table(PREDICTIONS)} (county INT NOT NULL, "
        "is_business BOOLEAN NOT NULL, product_type INT NOT NULL, is_consumption BOOLEAN NOT NULL, "
        "datetime TIMESTAMP_NTZ NOT NULL, forecast_kwh DOUBLE, model_version STRING NOT NULL, "
        "origin_manifest_id STRING NOT NULL, batch_id STRING NOT NULL, run_id STRING NOT NULL, "
        "accepted_at TIMESTAMP NOT NULL) "
        "USING DELTA"
    )
