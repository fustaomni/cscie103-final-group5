# src/prosumers_pipeline/quality/reconcile.py
"""The daily job's reconcile task in a reduced form: the probe's record against the report.

The task reads report_published and the probe's ops_probe_results table;
contracts/job-dag.toml calls the latter input probe_results. It counts the rows of
report_published by publication and county again, as visible to the session that runs the
task, and compares them with the rows of ops_probe_results. After both singleton checks
pass and the grouped triples agree, it attempts to overwrite the rows of ops_reconciliation
with one row, supplying the publication id, its row count, the number of matching county
groups, the security state the probe rows carry and the given time. A target with the
declared schema stores them in the columns of those names.

What this module does not do. It does not compare totals across bronze, silver and gold:
the job's declaration gives this task no such read. It derives no run-completion status and
writes no run record. ops_reconciliation holds the result of the last successful overwrite.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime

from pyspark.sql import SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.gold.tables import REPORT_PUBLISHED
from prosumers_pipeline.quality.probe import PROBE_RESULTS
from prosumers_pipeline.runtime import Names, log, session, settings

RECONCILIATION = "ops_reconciliation"
# The declared column order of ops_reconciliation, each column with its Spark type.
TARGET = (
    ("publication_id", "string"),
    ("published_rows", "bigint"),
    ("counties", "int"),
    ("security_state", "string"),
    ("reconciled_at", "timestamp"),
)


class ReconcileError(RuntimeError):
    """The probe record failed a state, publication or count check."""


def create_reconciliation(spark: SparkSession, names: Names) -> None:
    """Create ops_reconciliation when it is missing."""
    columns = ", ".join(f"{name} {kind.upper()} NOT NULL" for name, kind in TARGET)
    spark.sql(f"CREATE TABLE IF NOT EXISTS {names.table(RECONCILIATION)} ({columns}) USING DELTA")


def record_reconciliation(
    spark: SparkSession, names: Names, *, reconciled_at: datetime
) -> tuple[str, int]:
    """Attempt to overwrite ops_reconciliation with one row after the three checks pass.

    Refused before ops_reconciliation is created or written: probe rows whose set of observed
    state values has a size other than one, null counted as a value; probe rows whose set of
    observed publication-id values has a size other than one, null counted as a value; and
    probe rows whose publication, county and count are not the publication, county and count
    of the rows of report_published visible now. An empty ops_probe_results is refused by
    the first of the three.

    Returns the string form of the observed publication id and the sum of the accepted
    probe counts.
    """
    probed = spark.table(names.table(PROBE_RESULTS)).collect()
    states = {row["security_state"] for row in probed}
    if len(states) != 1:
        raise ReconcileError(f"{PROBE_RESULTS} does not hold exactly one security state")
    recorded = Counter(
        (row["publication_id"], row["county"], row["published_rows"]) for row in probed
    )
    publications = {publication for publication, _, _ in recorded}
    if len(publications) != 1:
        raise ReconcileError(f"{PROBE_RESULTS} does not name exactly one publication")
    counted = (
        spark.table(names.table(REPORT_PUBLISHED))
        .groupBy("publication_id", "county")
        .agg(fn.count(fn.lit(1)).alias("published_rows"))
        .collect()
    )
    published = Counter(
        (row["publication_id"], row["county"], row["published_rows"]) for row in counted
    )
    if recorded != published:
        raise ReconcileError(
            f"{PROBE_RESULTS} holds {len(probed)} county rows that are not the "
            f"{len(counted)} county counts of {REPORT_PUBLISHED}"
        )
    (publication,) = publications
    total = sum(count for _, _, count in recorded)
    (state,) = states
    create_reconciliation(spark, names)
    row = (publication, total, len(probed), state, reconciled_at)
    frame = spark.createDataFrame([row], ", ".join(f"{name} {kind}" for name, kind in TARGET))
    frame.write.insertInto(names.table(RECONCILIATION), overwrite=True)
    return str(publication), total


def main() -> None:
    """Run the reconcile stage of the daily job."""
    spark, known = session(), settings()
    publication, rows = record_reconciliation(spark, known.names, reconciled_at=datetime.now(UTC))
    log(f"{RECONCILIATION}: publication {publication}, {rows} rows, as the probe recorded them")
