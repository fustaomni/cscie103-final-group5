# src/prosumers_pipeline/quality/verify.py
"""The daily job's verify task: the checks on report_staging before the commit (B.12)."""

from __future__ import annotations

from prosumers_pipeline.gold.report import verify_staging
from prosumers_pipeline.runtime import log, session, settings


def main() -> None:
    """Run the verify stage of the daily job."""
    spark, known = session(), settings()
    verify_staging(spark, known.names, binding=known.names.catalog is not None)
    log("report_staging may be published")
