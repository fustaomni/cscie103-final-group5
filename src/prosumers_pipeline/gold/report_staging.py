# src/prosumers_pipeline/gold/report_staging.py
"""The daily job's report_staging task: the fact FULL OUTER JOIN predictions, staged (B.12)."""

from __future__ import annotations

from prosumers_pipeline.gold.report import stage_report
from prosumers_pipeline.runtime import log, session, settings


def main() -> None:
    """Run the report_staging stage of the daily job."""
    spark, known = session(), settings()
    log(f"report_staging holds publication {stage_report(spark, known.names)}")
