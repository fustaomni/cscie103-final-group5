# src/prosumers_pipeline/silver/job.py
"""The daily job's ingest_silver task: the stream from bronze to silver of each source (B.4).

Each source has its own checkpoint. Rows that break a rule go to silver_quarantine, one
table for the seven sources.
"""

from __future__ import annotations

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
