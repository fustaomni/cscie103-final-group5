# src/prosumers_pipeline/quality/job.py
"""The quality entry point: the join checks, the quarantine count, daily completeness.

The daily job's dispositions task runs this entry point (resources/daily_job.yml).

Each read of silver train, of the two price tables and of the quarantine that the task
reaches requests the version held by the manifest selected by the configured run_id in that
namespace (INT-004). The manifest is looked up by the settings' run_id before the join
checks run, so a run whose lookup is refused stops before ops_daily_completeness is created
or written.
"""

from __future__ import annotations

from datetime import UTC, datetime

from prosumers_pipeline.bronze.manifest import pinned, read_pinned
from prosumers_pipeline.quality.completeness import LOCAL_ZONE, write_completeness
from prosumers_pipeline.quality.joins import check_joins
from prosumers_pipeline.runtime import log, session, settings
from prosumers_pipeline.sources import QUARANTINE


def main() -> None:
    """Run the quality checks of the daily job."""
    spark, known = session(), settings()
    versions = pinned(spark, known.names, known.run_id)
    for report in check_joins(spark, known.names, versions):
        log(
            f"{report.join}: {report.train_rows} train rows, {report.unmatched_rows} unmatched "
            f"({report.unmatched_outside_span} outside the loaded span), {report.rule} rule"
        )
    # A bad row is counted in the run log, by source and rule (B.7).
    quarantine = read_pinned(spark, known.names, QUARANTINE, versions)
    quarantined = quarantine.groupBy("source", "rule").count()
    for row in quarantined.orderBy("source", "rule").collect():
        log(f"quarantine: {row['source']} {row['rule']} {row['count']}")
    now = datetime.now(UTC)
    today = now.astimezone(LOCAL_ZONE).date()
    write_completeness(spark, known.names, as_of=today, reconciled_at=now, versions=versions)
