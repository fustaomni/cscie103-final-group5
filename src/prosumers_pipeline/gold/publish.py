# src/prosumers_pipeline/gold/publish.py
"""The daily job's publish task: report_published replaced in one INSERT OVERWRITE (B.12)."""

from __future__ import annotations

from prosumers_pipeline.gold.report import publish
from prosumers_pipeline.runtime import log, session, settings


def main() -> None:
    """Run the publish stage of the daily job."""
    spark, known = session(), settings()
    publish(spark, known.names)
    log("report_published holds this run's publication")
