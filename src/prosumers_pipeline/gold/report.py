# src/prosumers_pipeline/gold/report.py
"""Gold: report_published, the fact joined to the predictions, over the full history (B.12).

Three steps, one job task each. report_staging computes the fact FULL OUTER JOIN predictions
into the table report_staging. verify checks the staged rows before anything is published.
publish replaces report_published from report_staging with INSERT OVERWRITE, which is one
commit and keeps the table's NOT NULL rules, comments, row filter and grants.

Hours before the first forecast are included, with forecast and error NULL. A forecast with
no actual yet is included too: a forecast exists before its actual (PDF p.10).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from datetime import date, timedelta

from pyspark.sql import Column as SparkColumn
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.gold.extension import within_tolerance
from prosumers_pipeline.gold.fact import KEY, one_row_per_key, write_dates
from prosumers_pipeline.gold.tables import (
    CONTRACT_PROPERTY,
    DIM_COUNTY,
    DIM_DATE,
    DIM_PRODUCT_TYPE,
    FACT,
    GOLD_CONTRACT,
    PREDICTIONS,
    REPORT_PUBLISHED,
    REPORT_STAGING,
)
from prosumers_pipeline.runtime import Names, settings

MATCHED = "MATCHED"
PENDING_ACTUAL = "PENDING_ACTUAL"
NO_FORECAST = "NO_FORECAST"
# The columns of report_published, in the table's order (gold/ddl.sql).
REPORT_COLUMNS = (
    *KEY,
    "local_date",
    "county_name",
    "product_type_name",
    "actual_kwh",
    "forecast_kwh",
    "error_kwh",
    "electricity_price_eur_mwh",
    "gas_price_low_eur_mwh",
    "gas_price_high_eur_mwh",
    "row_status",
    "origin_model_version",
    "publication_id",
    "published_at",
    "reporting_cutoff",
    "as_of_date",
    "day_offset",
    "gold_origin_manifest_id",
    "forecast_origin_manifest_id",
    "gold_fingerprint",
    "predictions_fingerprint",
)
# The two columns that name one publication attempt. verify compares every other column:
# the key, the values, the status and the lineage (PDF p.8, result_equivalent).
ATTEMPT_COLUMNS = ("publication_id", "published_at")
BUSINESS_COLUMNS = tuple(name for name in REPORT_COLUMNS if name not in ATTEMPT_COLUMNS)
# THE SECURITY HOLD LIVES ON THE TABLE (B.12, contracts/probe-identity.toml on_failure
# REVOKE_AND_SECURITY_HOLD): the publication a failed probe found, kept as a table property so
# every later publish reads it before it writes, as it reads the contract version.
HOLD_PROPERTY = "report.security_hold"
# The one privilege the incident path withdraws (B.12): no reader keeps SELECT on a held batch.
REVOKED = "SELECT"


class VerifyError(Exception):
    """The staged report is not what the fact and the predictions give."""


class ContractVersionError(Exception):
    """report_published was created under another version of the gold contract."""


class ProbeError(Exception):
    """The post-publish probe found report_published is not the batch that was verified."""


class HeldError(Exception):
    """report_published is under a security hold, so no batch is published over it."""


def _fingerprint(frame: DataFrame) -> SparkColumn:
    """A content hash of a table: the sum of a hash of each row, so row order does not count."""
    parts = [fn.coalesce(fn.col(name).cast("string"), fn.lit("NULL")) for name in frame.columns]
    hashed = fn.xxhash64(fn.concat_ws("|", *parts)).cast("decimal(38,0)")
    return fn.coalesce(fn.sum(hashed), fn.lit(0).cast("decimal(38,0)"))


def report_rows(spark: SparkSession, names: Names, as_of: date | None = None) -> DataFrame:
    """The business columns of the report, computed from the fact and the predictions.

    as_of is the replayed day on which the newest forecast was issued. Without one it is the
    day before the last forecast date, or the fact's last date when there is no forecast.
    """
    fact = spark.table(names.table(FACT))
    predictions = spark.table(names.table(PREDICTIONS))
    gold = fact.select(
        *[fn.col(name).alias(f"g_{name}") for name in KEY],
        fn.col("energy_kwh").alias("actual_kwh"),
        "electricity_price_eur_mwh",
        "gas_price_low_eur_mwh",
        "gas_price_high_eur_mwh",
        fn.col("origin_manifest_id").alias("gold_origin_manifest_id"),
    )
    # predictions names its hour datetime (contracts/gold-shapes.toml, shares_grain).
    # The two flags are BOOLEAN in gold. A predictions table that keeps them as 0 and 1 is
    # read the same way: the cast leaves a BOOLEAN as it is.
    flags = ("is_business", "is_consumption")
    forecast = predictions.select(
        *[
            (fn.col(name).cast("boolean") if name in flags else fn.col(name)).alias(f"p_{name}")
            for name in KEY[:-1]
        ],
        fn.col("datetime").alias("p_hour_local"),
        "forecast_kwh",
        fn.col("model_version").alias("origin_model_version"),
        fn.col("origin_manifest_id").alias("forecast_origin_manifest_id"),
    )
    on_key = [fn.col(f"g_{name}") == fn.col(f"p_{name}") for name in KEY]
    joined = gold.join(forecast, on_key, "full_outer")
    in_fact, in_forecast = fn.col("g_county").isNotNull(), fn.col("p_county").isNotNull()
    status = (
        fn.when(in_fact & in_forecast, MATCHED)
        .when(in_forecast, PENDING_ACTUAL)
        .otherwise(NO_FORECAST)
    )
    keyed = joined.select(
        *[fn.coalesce(fn.col(f"g_{name}"), fn.col(f"p_{name}")).alias(name) for name in KEY],
        "actual_kwh",
        "forecast_kwh",
        "electricity_price_eur_mwh",
        "gas_price_low_eur_mwh",
        "gas_price_high_eur_mwh",
        status.alias("row_status"),
        "origin_model_version",
        "gold_origin_manifest_id",
        "forecast_origin_manifest_id",
    ).withColumn("local_date", fn.col("hour_local").cast("date"))
    counties = spark.table(names.table(DIM_COUNTY)).select(
        fn.col("county").alias("dim_county"), "county_name"
    )
    products = spark.table(names.table(DIM_PRODUCT_TYPE)).select(
        fn.col("product_type").alias("dim_product_type"), "product_type_name"
    )
    named = keyed.join(counties, fn.col("county") == fn.col("dim_county"), "left").join(
        products, fn.col("product_type") == fn.col("dim_product_type"), "left"
    )
    last_forecast = fn.date_sub(fn.max(fn.col("datetime").cast("date")), 1)
    run = (
        fact.agg(
            fn.max("max_data_block_id").alias("reporting_cutoff"),
            fn.max("local_date").alias("last_fact_date"),
            _fingerprint(fact).alias("gold_fingerprint"),
        )
        .crossJoin(
            predictions.agg(
                last_forecast.alias("last_forecast_day"),
                _fingerprint(predictions).alias("predictions_fingerprint"),
            )
        )
        .withColumn(
            "as_of_date",
            fn.lit(as_of)
            if as_of is not None
            else fn.coalesce(fn.col("last_forecast_day"), fn.col("last_fact_date")),
        )
    )
    error = fn.when(
        (fn.col("row_status") == MATCHED) & fn.col("actual_kwh").isNotNull(),
        fn.col("forecast_kwh") - fn.col("actual_kwh"),
    )
    return (
        named.crossJoin(fn.broadcast(run))
        .withColumn("error_kwh", error)
        .withColumn("day_offset", fn.datediff(fn.col("local_date"), fn.col("as_of_date")))
        .select(*BUSINESS_COLUMNS)
    )


def stage_report(spark: SparkSession, names: Names, as_of: date | None = None) -> str:
    """Replace report_staging with the report of this run, and return its publication ID.

    dim_date is written again first, so that it reaches the last date a forecast is for:
    the scoring task has run since gold_merge wrote the dimensions.
    """
    write_dates(spark, names, None if as_of is None else as_of + timedelta(days=1))
    publication = str(uuid.uuid4())
    staged = (
        report_rows(spark, names, as_of)
        .withColumn("publication_id", fn.lit(publication))
        .withColumn("published_at", fn.current_timestamp())
        .select(*REPORT_COLUMNS)
    )
    staged.write.insertInto(names.table(REPORT_STAGING), overwrite=True)
    return publication


# THE TYPE SHOW EFFECTIVE POLICIES GIVES A ROW FILTER POLICY (F.217).
ROW_FILTER_POLICY = "ROW_FILTER"


def binding_holds(own_filters: int, policy_types: Iterable[str]) -> bool:
    """True when a table has a row filter of its own or a row filter policy in effect (F.217)."""
    return own_filters > 0 or ROW_FILTER_POLICY in {kind.upper() for kind in policy_types}


def effective_policy_types(rows: Iterable[dict[str, object]]) -> tuple[str, ...]:
    """The type of each policy SHOW EFFECTIVE POLICIES lists, whatever its column is called."""
    found: list[str] = []
    for row in rows:
        for key, value in row.items():
            if key.replace(" ", "_").lower() == "policy_type" and isinstance(value, str):
                found.append(value)
    return tuple(found)


def filter_is_bound(spark: SparkSession, names: Names, table: str) -> bool:
    """True when a row filter protects the table: its own, or an ABAC policy in effect (F.217).

    information_schema.row_filters lists only a table's own filter, never one a catalog ABAC
    policy derives (D.12), so the policies in effect on the table, inherited ones included,
    are read as well.
    """
    filters = spark.table(f"`{names.catalog}`.information_schema.row_filters")
    bound = filters.filter(
        (filters["table_schema"] == names.schema) & (filters["table_name"] == table)
    )
    shown = spark.sql(f"SHOW EFFECTIVE POLICIES ON TABLE {names.table(table)}").collect()
    return binding_holds(bound.count(), effective_policy_types(row.asDict() for row in shown))


def verify_staging(
    spark: SparkSession, names: Names, as_of: date | None = None, *, binding: bool
) -> None:
    """Stop unless report_staging may be published.

    The checks, in order: the grain is unique; the sum of actual energy equals the fact's, one
    direction at a time; the staged rows equal the fact FULL OUTER JOIN predictions, computed
    again here, by EXCEPT ALL in both directions on the business columns; no staged row lacks
    its county, product type or date in the dimensions; and, where binding is true, the row
    filter is bound to report_published.
    """
    staged = spark.table(names.table(REPORT_STAGING))
    try:
        one_row_per_key(staged, KEY, REPORT_STAGING)
    except Exception as error:
        raise VerifyError(str(error)) from error
    fact = spark.table(names.table(FACT))
    for direction in (True, False):
        of_fact = fact.filter(fn.col("is_consumption") == direction).agg(fn.sum("energy_kwh"))
        of_staged = staged.filter(fn.col("is_consumption") == direction).agg(fn.sum("actual_kwh"))
        one, other = of_fact.first(), of_staged.first()
        if one is None or other is None or not within_tolerance(one[0], other[0]):
            raise VerifyError(
                f"is_consumption={direction}: the staged actual energy does not sum to the fact's"
            )
    business = staged.select(*BUSINESS_COLUMNS)
    again = report_rows(spark, names, as_of)
    only_staged = business.exceptAll(again).count()
    only_computed = again.exceptAll(business).count()
    if only_staged or only_computed:
        raise VerifyError(
            f"{only_staged} staged rows are not in the fact joined to the predictions, and "
            f"{only_computed} rows of that join are not staged"
        )
    dimensions = (
        (DIM_COUNTY, "county"),
        (DIM_PRODUCT_TYPE, "product_type"),
        (DIM_DATE, "local_date"),
    )
    for dimension, column in dimensions:
        known = spark.table(names.table(dimension)).select(column)
        missing = staged.join(known, column, "left_anti").count()
        if missing:
            raise VerifyError(f"{missing} staged rows have a {column} that {dimension} lacks")
    if binding and not filter_is_bound(spark, names, REPORT_PUBLISHED):
        raise VerifyError(f"no row filter is bound to {REPORT_PUBLISHED}")


def _properties(spark: SparkSession, names: Names) -> dict[str, str]:
    """The table properties of report_published."""
    rows = spark.sql(f"SHOW TBLPROPERTIES {names.table(REPORT_PUBLISHED)}").collect()
    return {row["key"]: row["value"] for row in rows}


def recorded_contract(spark: SparkSession, names: Names) -> str | None:
    """The gold contract version report_published was created under."""
    return _properties(spark, names).get(CONTRACT_PROPERTY)


def probe_published(spark: SparkSession, names: Names) -> list[str]:
    """What the post-publish probe finds wrong: report_published must be the verified stage.

    Every column is compared, the publication ID included, by EXCEPT ALL in both directions,
    so a row lost, added, doubled or changed after the commit is found.
    """
    published = spark.table(names.table(REPORT_PUBLISHED)).select(*REPORT_COLUMNS)
    staged = spark.table(names.table(REPORT_STAGING)).select(*REPORT_COLUMNS)
    only_published = published.exceptAll(staged).count()
    only_staged = staged.exceptAll(published).count()
    if not (only_published or only_staged):
        return []
    return [
        f"{only_published} published rows are not in the verified stage, and "
        f"{only_staged} staged rows are not published"
    ]


def revoke_sql(names: Names, readers: Iterable[str]) -> tuple[str, ...]:
    """The incident path's statements: SELECT on report_published revoked from each reader.

    REVOKE succeeds whether or not the privilege was held, so the incident path can repeat it;
    Unity Catalog has no DENY, so withdrawing the grant is the only way to stop reads.
    """
    published = names.table(REPORT_PUBLISHED)
    return tuple(
        # A grant change, not a query: the privilege is named data, the table a governed name,
        # and each principal is backtick-quoted with its own backticks doubled.
        f"REVOKE {REVOKED} ON TABLE {published} FROM `{reader.replace('`', '``')}`"
        for reader in readers
    )


def post_publish_probe(
    spark: SparkSession,
    names: Names,
    *,
    readers: Iterable[str] | None = None,
    issue: Callable[[str], object] | None = None,
) -> None:
    """Probe report_published after the commit; on a failure, revoke, hold, then stop.

    Access is withdrawn first, then report_published is marked held with the publication the
    probe found, so no later publish writes over it until the security hold is released.
    readers defaults to the run's reader groups and issue to spark.sql; a test passes both.
    """
    found = probe_published(spark, names)
    if not found:
        return
    run: Callable[[str], object] = spark.sql if issue is None else issue
    groups = settings().groups.readers if readers is None else tuple(readers)
    for statement in revoke_sql(names, groups):
        run(statement)
    first = spark.table(names.table(REPORT_STAGING)).select("publication_id").first()
    held = "unidentified" if first is None else str(first[0])
    spark.sql(
        f"ALTER TABLE {names.table(REPORT_PUBLISHED)} "
        f"SET TBLPROPERTIES ('{HOLD_PROPERTY}' = '{held}')"
    )
    raise ProbeError("; ".join(found))


def publish(
    spark: SparkSession,
    names: Names,
    *,
    readers: Iterable[str] | None = None,
    issue: Callable[[str], object] | None = None,
) -> None:
    """Replace report_published with report_staging in one commit, then probe it.

    The contract version is checked first, so a table created under another version of the
    gold contract is not written at all; a table under a security hold is not written either.
    The post-publish probe then reads the committed table (post_publish_probe).
    """
    properties = _properties(spark, names)
    recorded = properties.get(CONTRACT_PROPERTY)
    if recorded != GOLD_CONTRACT:
        raise ContractVersionError(
            f"{REPORT_PUBLISHED} records the contract {recorded!r}; "
            f"this code writes {GOLD_CONTRACT!r}"
        )
    held = properties.get(HOLD_PROPERTY)
    if held:
        raise HeldError(
            f"{REPORT_PUBLISHED} is held after the failed probe of publication {held}; "
            "nothing is published until the security hold is released"
        )
    staged = spark.table(names.table(REPORT_STAGING)).select(*REPORT_COLUMNS)
    staged.write.insertInto(names.table(REPORT_PUBLISHED), overwrite=True)
    post_publish_probe(spark, names, readers=readers, issue=issue)
