# src/prosumers_pipeline/silver/job.py
"""The daily job's ingest_silver task: the stream from bronze to silver of each source (B.4).

Each source has its own checkpoint. Rows that break a rule go to silver_quarantine, one
table for the seven sources.

THE FROZEN PROFILE IS BUILT HERE (F.210). Once silver train is written, this task builds
ops_expected_coverage from the training period if it was never built, so the dispositions task
downstream reads a profile that exists. A fresh namespace has none, and prod run
958819045199152 failed on TABLE_OR_VIEW_NOT_FOUND because no task built it.
"""

from __future__ import annotations

from prosumers_pipeline.quality.coverage import EXPECTED_COVERAGE, build_once
from prosumers_pipeline.runtime import checkpoint, log, session, settings
from prosumers_pipeline.silver.delta_stream import run_silver_stream
from prosumers_pipeline.sources import QUARANTINE, SOURCES


def main() -> None:
    """Run the silver layer of the daily job."""
    spark, known = session(), settings()
    quarantine = known.names.table(QUARANTINE)
    checkpoint(known, "silver", "before")
    for source in SOURCES:
        silver = known.names.table(source.silver)
        run_silver_stream(
            spark,
            source,
            bronze=known.names.table(source.bronze),
            silver=silver,
            quarantine=quarantine,
            checkpoint=f"{known.checkpoints}/silver_{source.name}",
        )
        log(f"{source.silver}: {spark.table(silver).count()} rows")
    checkpoint(known, "silver", "after")
    added = build_once(spark, known.names)
    log(f"{EXPECTED_COVERAGE}: {added} unit(s) added")
