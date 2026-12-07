# src/prosumers_pipeline/quality/job.py
"""The quality entry point: the join checks, the quarantine count, daily completeness.

The daily job's dispositions task runs this entry point (resources/daily_job.yml).

The task reads the latest silver. Reading the versions the batch manifest records for the
run (the run consistency gate, PDF p.18 section D) is not built here: it comes with the
manifest task.
"""

from __future__ import annotations

from datetime import UTC, datetime

from prosumers_pipeline.quality.completeness import LOCAL_ZONE, write_completeness
from prosumers_pipeline.quality.joins import check_joins
from prosumers_pipeline.runtime import log, session, settings
from prosumers_pipeline.sources import QUARANTINE


def main() -> None:
    """Run the quality checks of the daily job."""
    spark, known = session(), settings()
    for report in check_joins(spark, known.names):
        log(
            f"{report.join}: {report.train_rows} train rows, {report.unmatched_rows} unmatched "
            f"({report.unmatched_outside_span} outside the loaded span), {report.rule} rule"
        )
    # A bad row is counted in the run log, by source and rule (B.7).
    quarantined = spark.table(known.names.table(QUARANTINE)).groupBy("source", "rule").count()
    for row in quarantined.orderBy("source", "rule").collect():
        log(f"quarantine: {row['source']} {row['rule']} {row['count']}")
    now = datetime.now(UTC)
    today = now.astimezone(LOCAL_ZONE).date()
    write_completeness(spark, known.names, as_of=today, reconciled_at=now)
