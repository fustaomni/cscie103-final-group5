# src/prosumers_pipeline/quality/probe.py
"""The daily job's probe task in a reduced form: report_published counted, never verified.

contracts/probe-identity.toml asks for one probe principal per region. This task selects no
regional identities and does not test their isolation, so it verifies no reader's access and
supplies no verified state. It counts the rows of report_published by publication and county,
as visible to the session that runs the task, and overwrites the rows of ops_probe_results
with those counts, supplying the security state SECURITY_INCOMPLETE
(contracts/first-publication.toml, security_states). A target with the declared schema stores
that state in security_state.

What this module does not do. It does not compare a count with report_staging, revoke a
grant or place a security hold: publish separately compares its visible published and staged
rows and handles a difference there (gold/report.py, post_publish_probe).
ops_probe_results holds the result of the last successful overwrite.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pyspark.sql import SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.gold.report import filter_is_bound
from prosumers_pipeline.gold.tables import REPORT_PUBLISHED
from prosumers_pipeline.runtime import Names, log, session, settings

PROBE_RESULTS = "ops_probe_results"
# The state this reduced probe supplies.
SECURITY_INCOMPLETE = "SECURITY_INCOMPLETE"
# The declared column order of ops_probe_results, each column with its Spark type.
TARGET = (
    ("publication_id", "string"),
    ("county", "int"),
    ("published_rows", "bigint"),
    ("security_state", "string"),
    ("probed_at", "timestamp"),
)


class ProbeRecordError(RuntimeError):
    """report_published cannot be recorded as it stands."""


def create_probe_results(spark: SparkSession, names: Names) -> None:
    """Create ops_probe_results when it is missing."""
    columns = ", ".join(f"{name} {kind.upper()} NOT NULL" for name, kind in TARGET)
    spark.sql(f"CREATE TABLE IF NOT EXISTS {names.table(PROBE_RESULTS)} ({columns}) USING DELTA")


def record_probe(spark: SparkSession, names: Names, *, probed_at: datetime) -> tuple[str, int]:
    """Overwrite ops_probe_results with the county counts of the rows the session sees.

    Refused before ops_probe_results is created or written: where the names carry a catalog,
    a lookup that reports no row filter bound to report_published; and visible rows that are
    not at least one row, every one with the same non-null publication id.

    Returns the publication id and the number of county rows written.
    """
    if names.catalog and not filter_is_bound(spark, names, REPORT_PUBLISHED):
        raise ProbeRecordError(f"the lookup reports no row filter bound to {REPORT_PUBLISHED}")
    counted = (
        spark.table(names.table(REPORT_PUBLISHED))
        .groupBy("publication_id", "county")
        .agg(fn.count(fn.lit(1)).alias("published_rows"))
        .collect()
    )
    publications = {row["publication_id"] for row in counted}
    if len(publications) != 1 or None in publications:
        raise ProbeRecordError(
            f"the visible rows of {REPORT_PUBLISHED} do not carry one non-null publication id"
        )
    (publication,) = publications
    create_probe_results(spark, names)
    rows = [
        (publication, row["county"], row["published_rows"], SECURITY_INCOMPLETE, probed_at)
        for row in counted
    ]
    frame = spark.createDataFrame(rows, ", ".join(f"{name} {kind}" for name, kind in TARGET))
    frame.write.insertInto(names.table(PROBE_RESULTS), overwrite=True)
    return str(publication), len(rows)


def main() -> None:
    """Run the probe stage of the daily job."""
    spark, known = session(), settings()
    publication, counties = record_probe(spark, known.names, probed_at=datetime.now(UTC))
    log(f"{PROBE_RESULTS}: publication {publication}, {counties} counties, {SECURITY_INCOMPLETE}")
